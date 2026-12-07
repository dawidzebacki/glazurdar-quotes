"""HTML to PDF with Playwright and Chromium: the same engine on a laptop and on the server.

Setup, once per machine: `uv run python -m playwright install chromium`
(on Linux CI add `--with-deps` for the system libraries and fonts).
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape

from core.render.config import RenderConfig
from core.render.document import Document

_env = Environment(
    loader=PackageLoader("core.render", "templates"),
    autoescape=select_autoescape(["html", "j2"], default_for_string=True, default=True),
    trim_blocks=True,
    lstrip_blocks=True,
)

_FOOTER = (
    '<div style="width:100%;font-size:8.5pt;color:#555;text-align:center;'
    'font-family:Arial,sans-serif">Strona <span class="pageNumber"></span> z '
    '<span class="totalPages"></span></div>'
)

# Containers: small /dev/shm (64 MB) and no GPU. Without these Chromium can crash while printing.
CHROMIUM_ARGS = ["--disable-gpu", "--disable-dev-shm-usage", "--no-zygote"]


def render_html(doc: Document, cfg: RenderConfig | None = None) -> str:
    cfg = cfg or RenderConfig()
    css = (
        resources.files("core.render.templates")
        .joinpath("quote.css")
        .read_text(encoding="utf-8")
        .replace("{{ font_family }}", cfg.font_family)
    )
    return _env.get_template("quote.html.j2").render(d=doc, css=css)


def available_engine() -> str | None:
    """'playwright' when Chromium can be launched, otherwise None."""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            p.chromium.launch(args=CHROMIUM_ARGS).close()
    except Exception:  # missing browser, missing system libraries, blocked by policy
        return None
    return "playwright"


def html_to_pdf(html: str, out: Path) -> str:
    """Write the PDF. Returns the engine name. Raises when Chromium is not installed."""
    from playwright.sync_api import sync_playwright

    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=CHROMIUM_ARGS)
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            page.pdf(
                path=str(out),
                format="A4",
                print_background=True,
                display_header_footer=True,
                header_template="<span></span>",
                footer_template=_FOOTER,
                margin={"top": "16mm", "bottom": "18mm", "left": "15mm", "right": "15mm"},
            )
        finally:
            browser.close()
    return "playwright"
