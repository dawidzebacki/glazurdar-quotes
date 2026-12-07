# GlazurDar wyceny: uruchamianie panelu na tym komputerze (Windows PowerShell 5.1, bez dodatkowych narzedzi).
#   GlazurDar.ps1 start      pierwszy raz: przygotowanie, potem zwykly start i otwarcie przegladarki
#   GlazurDar.ps1 stop       zatrzymanie (dane zostaja)
#   GlazurDar.ps1 update     git pull i przebudowa
#   GlazurDar.ps1 status | logs
#   GlazurDar.ps1 backup     kopia bazy teraz (robi sie tez przy starcie i przy zatrzymaniu)
#   GlazurDar.ps1 restore <plik>   przywrocenie bazy z kopii (kasuje biezace dane)
#   GlazurDar.ps1 shortcut   skrot na pulpicie
# Nic nie wychodzi poza ten komputer. Plik ze stawkami (rates.private.yaml) lezy w glownym folderze repo.
param([string]$Action = "start", [string]$File = "")

$ErrorActionPreference = "Continue"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Deploy = Join-Path $Root "deploy"
$EnvFile = Join-Path $Deploy ".env.local"
if ($env:GLAZURDAR_ENVFILE) { $EnvFile = $env:GLAZURDAR_ENVFILE } # tylko do testow
$Port = 8080
$Docs = [Environment]::GetFolderPath("MyDocuments")
$BackupRoot = Join-Path $Docs "GlazurDar-kopie"
$BackupDir = Join-Path $BackupRoot "kopie"
$KeyDir = Join-Path $BackupRoot "klucze-NIE-GUBIC"
$Model = "qwen3:8b"
$Compose = @("compose", "--env-file", ".env.local", "-p", "glazurdar-local", "-f", "docker-compose.yml", "-f", "docker-compose.local.yml")

function Stop-WithMessage([string]$msg) {
    Write-Host ""
    Write-Host "BLAD: $msg" -ForegroundColor Red
    Write-Host ""
    Read-Host "Nacisnij Enter, zeby zamknac okno"
    exit 1
}

function Invoke-Compose {
    Push-Location $Deploy
    & docker @Compose @args | Out-Host
    $code = $LASTEXITCODE
    Pop-Location
    return $code
}

function Test-Http([string]$url) {
    try { $null = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3; return $true } catch { return $false }
}

function New-HexSecret([int]$bytes) {
    $b = New-Object byte[] $bytes
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return (($b | ForEach-Object { $_.ToString("x2") }) -join "")
}

function New-Base64Secret([bool]$urlSafe) {
    $b = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    $s = [Convert]::ToBase64String($b)
    if ($urlSafe) { $s = $s.Replace("+", "-").Replace("/", "_") }
    return $s
}

function Confirm-Docker {
    & docker info *> $null
    if ($LASTEXITCODE -eq 0) { return }
    $exe = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (-not (Test-Path $exe)) { Stop-WithMessage "Nie znaleziono Docker Desktop. Zainstaluj go z docker.com i uruchom ten skrot ponownie." }
    Write-Host "Uruchamiam Docker Desktop (to moze potrwac do 2 minut)..."
    Start-Process $exe
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 2
        & docker info *> $null
        if ($LASTEXITCODE -eq 0) { return }
    }
    Stop-WithMessage "Docker Desktop nie wystartowal. Otworz go recznie, poczekaj az pokaze 'Engine running' i sprobuj ponownie."
}

function Confirm-Ollama {
    if (-not (Test-Http "http://localhost:11434/api/tags")) {
        $cmd = Get-Command ollama -ErrorAction SilentlyContinue
        if (-not $cmd) { Stop-WithMessage "Nie znaleziono Ollamy. Zainstaluj ja z ollama.com i uruchom ten skrot ponownie." }
        Write-Host "Uruchamiam Ollame..."
        Start-Process -FilePath $cmd.Source -ArgumentList "serve" -WindowStyle Hidden
        for ($i = 0; $i -lt 15; $i++) {
            Start-Sleep -Seconds 1
            if (Test-Http "http://localhost:11434/api/tags") { break }
        }
        if (-not (Test-Http "http://localhost:11434/api/tags")) { Stop-WithMessage "Ollama nie odpowiada na porcie 11434." }
    }
    $tags = (Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -UseBasicParsing).Content
    if ($tags -notmatch [regex]::Escape($Model)) {
        Write-Host "Pobieram model $Model (kilka GB, jednorazowo)..."
        & ollama pull $Model
        if ($LASTEXITCODE -ne 0) { Stop-WithMessage "Nie udalo sie pobrac modelu $Model." }
    }
}

function New-EnvFile {
    if (Test-Path $EnvFile) { return }
    $mail = $env:ALLOWED_EMAILS
    if (-not $mail) { $mail = Read-Host "Podaj adres e-mail wlasciciela panelu (to jedyny adres z dostepem)" }
    if (-not $mail) { Stop-WithMessage "Brak adresu e-mail." }
    $lines = @(
        "# Tylko lokalnie. Utworzone przez desktop/GlazurDar.ps1. Nie commitowac.",
        "DOMAIN=localhost",
        "ACME_EMAIL=local@example.invalid",
        "LOCAL_PORT=$Port",
        "AUTH_SECRET=$(New-Base64Secret $false)",
        "AUTH_GOOGLE_ID=unused-in-local-mode",
        "AUTH_GOOGLE_SECRET=unused-in-local-mode",
        "ALLOWED_EMAILS=$mail",
        "API_TOKEN=$(New-HexSecret 24)",
        "CLIENT_DATA_KEY=$(New-Base64Secret $true)",
        "POSTGRES_PASSWORD=$(New-HexSecret 24)",
        "RATES_FILE=../rates.private.yaml",
        "TOOL_LLM_PROVIDER=ollama",
        "TOOL_LLM_MODEL=$Model",
        "OLLAMA_HOST=http://host.docker.internal:11434",
        "ANTHROPIC_API_KEY=",
        "BACKUP_AGE_RECIPIENT=age1localonlyplaceholder"
    )
    [IO.File]::WriteAllText($EnvFile, (($lines -join "`n") + "`n"), (New-Object Text.UTF8Encoding($false)))
    Write-Host "Utworzono deploy\.env.local. Zachowaj kopie tego pliku w bezpiecznym miejscu:" -ForegroundColor Yellow
    Write-Host "bez CLIENT_DATA_KEY nie da sie odczytac oryginalnych tekstow zapytan z kopii zapasowej." -ForegroundColor Yellow
}

function Get-EnvValue([string]$name) {
    $line = Get-Content $EnvFile | Where-Object { $_ -like "$name=*" } | Select-Object -First 1
    if ($line) { return $line.Substring($name.Length + 1) }
    return ""
}

function Set-EnvValue([string]$name, [string]$value) {
    $lines = @(Get-Content $EnvFile)
    $found = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -like "$name=*") { $lines[$i] = "$name=$value"; $found = $true }
    }
    if (-not $found) { $lines += "$name=$value" }
    [IO.File]::WriteAllText($EnvFile, (($lines -join "`n") + "`n"), (New-Object Text.UTF8Encoding($false)))
}

# Kopie sa szyfrowane kluczem age. Klucz prywatny i kopia .env.local leza w osobnym folderze:
# wrzuc ten folder na pendrive albo do chmury, bo bez niego kopii nie da sie odczytac.
function Confirm-Backup {
    New-Item -ItemType Directory -Force -Path $BackupDir, $KeyDir | Out-Null
    Set-EnvValue "BACKUP_DIR" ($BackupDir.Replace("\", "/"))
    if ((Get-EnvValue "BACKUP_AGE_RECIPIENT") -like "age1localonly*") {
        if ((Invoke-Compose build backup) -ne 0) { Stop-WithMessage "Nie udalo sie zbudowac obrazu kopii zapasowych." }
        # age-keygen pisze klucz na stdout, a komunikat o kluczu publicznym na stderr (stderr odrzucamy).
        $keyLines = @(& docker run --rm --entrypoint age-keygen glazurdar-backup:latest 2>$null | Where-Object { $_ -match "^(#|AGE-SECRET-KEY-)" })
        $out = ($keyLines -join "`n") + "`n"
        $pub = [regex]::Match($out, "# public key: (age1[a-z0-9]+)").Groups[1].Value
        if (-not $pub -or $out -notmatch "AGE-SECRET-KEY-") { Stop-WithMessage "Nie udalo sie wygenerowac klucza kopii zapasowych." }
        [IO.File]::WriteAllText((Join-Path $KeyDir "age-key.txt"), $out, (New-Object Text.UTF8Encoding($false)))
        Set-EnvValue "BACKUP_AGE_RECIPIENT" $pub
        Write-Host "Utworzono klucz kopii zapasowych w: $KeyDir" -ForegroundColor Yellow
        Write-Host "Skopiuj ten folder na pendrive lub do chmury. Bez niego kopii nie da sie odczytac." -ForegroundColor Yellow
    }
    Copy-Item $EnvFile (Join-Path $KeyDir "env.local.kopia") -Force
}

function Test-StackUp {
    Push-Location $Deploy
    $id = (& docker @Compose ps -q db 2>$null | Out-String).Trim()
    Pop-Location
    return [bool]$id
}

function Backup-Now([switch]$OnlyIfOld) {
    if ($OnlyIfOld) {
        $last = Get-ChildItem $BackupDir -Filter "glazurdar-*.age" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($last -and ((Get-Date) - $last.LastWriteTime).TotalHours -lt 20) { return }
    }
    Write-Host "Robie kopie bazy..."
    if ((Invoke-Compose run --rm --no-deps backup backup.sh) -ne 0) {
        Write-Host "UWAGA: kopia bazy nie powiodla sie." -ForegroundColor Red
    }
}

function Restore-Backup([string]$path) {
    if (-not $path) { Stop-WithMessage "Podaj plik kopii, np.: GlazurDar.ps1 restore glazurdar-20260101T020000Z.sql.gz.age" }
    $name = Split-Path $path -Leaf
    if (-not (Test-Path (Join-Path $BackupDir $name))) { Stop-WithMessage "Nie ma takiego pliku w $BackupDir" }
    $key = Join-Path $KeyDir "age-key.txt"
    if (-not (Test-Path $key)) { Stop-WithMessage "Brak klucza: $key" }
    Confirm-Docker
    Write-Host "Przywracanie NADPISZE obecne dane w panelu danymi z kopii: $name" -ForegroundColor Yellow
    if ((Read-Host "Wpisz TAK, zeby kontynuowac") -ne "TAK") { Write-Host "Anulowano."; return }
    if ((Invoke-Compose up -d db) -ne 0) { Stop-WithMessage "Nie udalo sie uruchomic bazy." }
    Push-Location $Deploy
    Get-Content -Raw $key | & docker @Compose run --rm -T --no-deps backup restore.sh "/backups/$name"
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { Stop-WithMessage "Przywracanie nie powiodlo sie." }
    Write-Host "Przywrocono. Uruchom panel ponownie." -ForegroundColor Green
}

function Start-Panel {
    if (-not (Test-Path (Join-Path $Root "rates.private.yaml"))) {
        Stop-WithMessage "Brak pliku rates.private.yaml w folderze $Root. To plik ze stawkami, ktorego nie ma w repozytorium."
    }
    Confirm-Docker
    Confirm-Ollama
    New-EnvFile
    Confirm-Backup
    Write-Host "Przygotowuje baze i aplikacje (pierwszy raz kilka minut)..."
    if ((Invoke-Compose build) -ne 0) { Stop-WithMessage "Budowanie obrazow nie powiodlo sie." }
    if ((Invoke-Compose up -d db) -ne 0) { Stop-WithMessage "Nie udalo sie uruchomic bazy." }
    for ($i = 0; $i -lt 30; $i++) {
        if ((Invoke-Compose exec -T db pg_isready -U glazurdar -d glazurdar) -eq 0) { break }
        Start-Sleep -Seconds 2
    }
    if ((Invoke-Compose run --rm --no-deps api python -m glazurdar_api.jobs migrate) -ne 0) { Stop-WithMessage "Migracja bazy nie powiodla sie." }
    if ((Invoke-Compose up -d --remove-orphans) -ne 0) { Stop-WithMessage "Nie udalo sie uruchomic aplikacji." }
    for ($i = 0; $i -lt 60; $i++) {
        if (Test-Http "http://localhost:$Port/api/healthz") {
            Write-Host "Gotowe: http://localhost:$Port" -ForegroundColor Green
            Start-Process "http://localhost:$Port"
            Backup-Now -OnlyIfOld
            return
        }
        Start-Sleep -Seconds 2
    }
    Stop-WithMessage "Panel nie odpowiada po 2 minutach. Uruchom: GlazurDar.ps1 logs"
}

switch ($Action) {
    "start"  { Start-Panel }
    "stop"   {
        Confirm-Docker
        if (Test-StackUp) { Backup-Now }
        Invoke-Compose down | Out-Null
        Write-Host "Zatrzymano. Dane zostaly zachowane."
    }
    "backup"  { Confirm-Docker; Backup-Now }
    "restore" { Restore-Backup $File }
    "status" { Invoke-Compose ps | Out-Null }
    "logs"   { Invoke-Compose logs --tail=100 | Out-Null }
    "update" {
        Push-Location $Root
        & git pull --ff-only
        $code = $LASTEXITCODE
        Pop-Location
        if ($code -ne 0) { Stop-WithMessage "git pull nie powiodl sie." }
        Start-Panel
    }
    "shortcut" {
        $desktop = [Environment]::GetFolderPath("Desktop")
        $shell = New-Object -ComObject WScript.Shell
        $lnk = $shell.CreateShortcut((Join-Path $desktop "GlazurDar wyceny.lnk"))
        $lnk.TargetPath = Join-Path $PSScriptRoot "start.cmd"
        $lnk.WorkingDirectory = $PSScriptRoot
        $lnk.Description = "Uruchamia panel wycen GlazurDar"
        $lnk.Save()
        $lnk2 = $shell.CreateShortcut((Join-Path $desktop "GlazurDar wyceny (zatrzymaj).lnk"))
        $lnk2.TargetPath = Join-Path $PSScriptRoot "stop.cmd"
        $lnk2.WorkingDirectory = $PSScriptRoot
        $lnk2.Save()
        Write-Host "Skroty utworzone na pulpicie."
    }
    default  { Write-Host "Uzycie: GlazurDar.ps1 start|stop|update|status|logs|shortcut" }
}
