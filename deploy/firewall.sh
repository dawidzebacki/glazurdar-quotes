#!/usr/bin/env bash
# Host firewall and SSH hardening for Ubuntu 24.04 (Oracle Cloud or Hetzner). Run once as root:
#   sudo ./deploy/firewall.sh
# It lets in only 22, 80 and 443. Oracle images ship restrictive iptables rules, so a rule that is
# missing there blocks traffic even when the Security List allows it. Docker publishes 80 and 443
# itself, so those rules go in DOCKER-USER, which Docker never rewrites.
# TEST FROM A SECOND SSH SESSION before closing the first one.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
echo iptables-persistent iptables-persistent/autosave_v4 boolean false | debconf-set-selections
echo iptables-persistent iptables-persistent/autosave_v6 boolean false | debconf-set-selections
apt-get install -y -qq iptables iptables-persistent netfilter-persistent >/dev/null

# --- INPUT: new connections to 22, 80, 443 only; replies, loopback, ping stay allowed ---------
iptables -F INPUT
iptables -A INPUT -i lo -j ACCEPT
iptables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A INPUT -p icmp --icmp-type echo-request -m limit --limit 5/s -j ACCEPT
iptables -A INPUT -p tcp --dport 22 -m conntrack --ctstate NEW -j ACCEPT
iptables -A INPUT -p tcp --dport 80 -m conntrack --ctstate NEW -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -m conntrack --ctstate NEW -j ACCEPT
iptables -A INPUT -p udp --dport 443 -j ACCEPT   # HTTP/3
iptables -P INPUT DROP

# --- DOCKER-USER: only 80 and 443 reach published container ports from outside ----------------
EXT_IF="$(ip route show default | awk '/default/ {print $5; exit}')"
iptables -N DOCKER-USER 2>/dev/null || true
iptables -F DOCKER-USER
iptables -A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
iptables -A DOCKER-USER ! -i "$EXT_IF" -j RETURN        # traffic between containers
iptables -A DOCKER-USER -i "$EXT_IF" -p tcp -m multiport --dports 80,443 -j RETURN
iptables -A DOCKER-USER -i "$EXT_IF" -p udp --dport 443 -j RETURN
iptables -A DOCKER-USER -i "$EXT_IF" -j DROP
netfilter-persistent save >/dev/null

# --- SSH: keys only, no root login ---------------------------------------------------------------
install -d /etc/ssh/sshd_config.d
cat > /etc/ssh/sshd_config.d/10-glazurdar-hardening.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
PubkeyAuthentication yes
MaxAuthTries 3
CONF
sshd -t && systemctl reload ssh
echo "firewall: done. Open: 22, 80, 443. SSH: keys only."
echo "Do not forget the Oracle Security List: allow 22, 80, 443 (and UDP 443) from 0.0.0.0/0."
