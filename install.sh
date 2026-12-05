#!/usr/bin/env bash
# Install the go/ link server (port 80) + dnsmasq (port 53) on macOS.
# Usage: sudo ./install.sh            (auto-detects LAN IP)
#        sudo LAN_IP=192.168.1.10 ./install.sh
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
PLIST_DST="/Library/LaunchDaemons/com.home.golink.plist"
BREW="${BREW:-/opt/homebrew/bin/brew}"
BREW_PREFIX="$("$BREW" --prefix)"
PYTHON="${PYTHON:-$(command -v python3)}"
FW=/usr/libexec/ApplicationFirewall/socketfilterfw

if [[ $EUID -ne 0 ]]; then
  echo "请使用 sudo 运行（绑定 80 和 53 端口需要管理员权限）：sudo $0"
  exit 1
fi

LAN_IP="${LAN_IP:-}"
if [[ -z "$LAN_IP" ]]; then
  for ifc in en0 en1 en2; do
    LAN_IP="$(ipconfig getifaddr "$ifc" 2>/dev/null || true)"
    [[ -n "$LAN_IP" ]] && break
  done
fi
if [[ -z "$LAN_IP" ]]; then
  echo "无法自动检测局域网 IP，请用 LAN_IP=x.x.x.x 指定"
  exit 1
fi
echo "==> 局域网 IP: $LAN_IP    Python: $PYTHON"

echo "==> 1. 安装 Go-Link 系统服务（端口 80）..."
sed -e "s#__PYTHON__#$PYTHON#g" -e "s#__DIR__#$DIR#g" \
  "$DIR/com.home.golink.plist.template" > "$PLIST_DST"
chown root:wheel "$PLIST_DST"
chmod 644 "$PLIST_DST"
launchctl bootout system/com.home.golink 2>/dev/null || true
launchctl bootstrap system "$PLIST_DST"
launchctl kickstart -k system/com.home.golink

echo "==> 2. 安装 dnsmasq（端口 53）..."
REAL_USER="${SUDO_USER:-$USER}"
if [[ ! -x "$BREW_PREFIX/sbin/dnsmasq" ]]; then
  sudo -u "$REAL_USER" "$BREW" install dnsmasq
fi
mkdir -p "$BREW_PREFIX/etc/dnsmasq.d"
sed "s#__LAN_IP__#$LAN_IP#g" "$DIR/dnsmasq.conf.template" > "$BREW_PREFIX/etc/dnsmasq.d/golink.conf"
CONF_LINE="conf-dir=$BREW_PREFIX/etc/dnsmasq.d/,*.conf"
grep -qF "$CONF_LINE" "$BREW_PREFIX/etc/dnsmasq.conf" 2>/dev/null || echo "$CONF_LINE" >> "$BREW_PREFIX/etc/dnsmasq.conf"
"$BREW" services restart dnsmasq

echo "==> 3. 防火墙放行..."
for app in "$PYTHON" "$(readlink -f "$PYTHON")" "$(readlink -f "$BREW_PREFIX/sbin/dnsmasq")"; do
  "$FW" --add "$app" >/dev/null || true
  "$FW" --unblockapp "$app" >/dev/null || true
done

echo ""
echo "✅ 部署完成！"
echo "   管理界面: http://$LAN_IP/  或  http://go/"
echo "   测试 DNS: dig @$LAN_IP go +short"
echo "   下一步: 在路由器里固定本机 IP 为 $LAN_IP，并把局域网 DNS 指向 $LAN_IP"
