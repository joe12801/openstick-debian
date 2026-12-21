#!/bin/bash
# Openstick UFI003 WiFi AP 一键配置脚本（可选）
# 用法: sudo bash openstick-hotspot.sh [SSID] [密码]
# 执行后: 热点 SSID=Openstick 密码=openstick 网关=192.168.4.1，SSH 可连 192.168.4.1
set -e
SSID="${1:-Openstick}"
PSK="${2:-openstick}"

mkdir -p /etc/NetworkManager/conf.d
cat > /etc/NetworkManager/conf.d/99-unmanage-wlan0.conf <<'CFG'
[keyfile]
unmanaged-devices=interface-name:wlan0
CFG

mkdir -p /etc/hostapd
cat > /etc/hostapd/hostapd.conf <<CFG
interface=wlan0
driver=nl80211
ctrl_interface=/run/hostapd
ssid=$SSID
country_code=CN
hw_mode=g
channel=6
ieee80211n=1
wmm_enabled=1
macaddr_acl=0
auth_algs=1
ignore_broadcast_ssid=0
wpa=2
wpa_passphrase=$PSK
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
CFG

mkdir -p /etc/systemd/network
cat > /etc/systemd/network/10-wlan0.network <<'CFG'
[Match]
Name=wlan0

[Network]
Address=192.168.4.1/24
ConfigureWithoutCarrier=yes
LinkLocalAddressing=no
IPv6AcceptRA=no
CFG

mkdir -p /etc/dnsmasq.d
cat > /etc/dnsmasq.d/hotspot.conf <<'CFG'
interface=wlan0
bind-dynamic
dhcp-range=192.168.4.10,192.168.4.200,255.255.255.0,24h
dhcp-option=option:router,192.168.4.1
dhcp-option=option:dns-server,192.168.4.1
CFG

echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/99-hotspot.conf
sysctl -q -w net.ipv4.ip_forward=1

rm -f /etc/systemd/system/hostapd.service
systemctl daemon-reload
systemctl enable systemd-networkd >/dev/null 2>&1 || true
systemctl enable hostapd >/dev/null 2>&1 || true
systemctl restart systemd-networkd
systemctl restart hostapd
systemctl restart dnsmasq
echo "热点已启动: SSID=$SSID  密码=$PSK  网关=192.168.4.1"
