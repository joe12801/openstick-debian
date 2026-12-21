#!/bin/bash
# Openstick UFI003 WiFi 热点配置脚本（hostapd + systemd-networkd + dnsmasq）
# 用法: sudo bash openstick-hotspot.sh [SSID] [密码]
# 默认: SSID=Openstick 密码=openstick 网关=192.168.4.1，SSH 可连 192.168.4.1
set -e
SSID="${1:-Openstick}"
PSK="${2:-openstick}"

# 1) NetworkManager 不再管理 wlan0（避免与 hostapd 抢网卡）
mkdir -p /etc/NetworkManager/conf.d
cat > /etc/NetworkManager/conf.d/99-unmanage-wlan0.conf <<'CFG'
[keyfile]
unmanaged-devices=interface-name:wlan0
CFG

# 2) hostapd 配置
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

# 3) wlan0 静态地址 192.168.4.1/24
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

# 4) dnsmasq 只服务 wlan0（dnsmasq-base 不带 service，这里自带一个单元）
mkdir -p /etc/dnsmasq.d
cat > /etc/dnsmasq.d/hotspot.conf <<'CFG'
interface=wlan0
bind-dynamic
dhcp-range=192.168.4.10,192.168.4.200,255.255.255.0,24h
dhcp-option=option:router,192.168.4.1
dhcp-option=option:dns-server,192.168.4.1
dhcp-leasefile=/run/dnsmasq-hotspot.leases
CFG

cat > /etc/systemd/system/dnsmasq-hotspot.service <<'CFG'
[Unit]
Description=dnsmasq DHCP/DNS for Openstick hotspot (wlan0)
After=network.target systemd-networkd.service
Wants=systemd-networkd.service

[Service]
Type=forking
PIDFile=/run/dnsmasq-hotspot.pid
ExecStart=/usr/sbin/dnsmasq --conf-file=/etc/dnsmasq.d/hotspot.conf --pid-file=/run/dnsmasq-hotspot.pid
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
CFG

# 5) 转发开关（以后做 4G/上游共享会用到）
echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/99-hotspot.conf
sysctl -q -w net.ipv4.ip_forward=1 2>/dev/null || true

systemctl daemon-reload
systemctl enable systemd-networkd hostapd dnsmasq-hotspot >/dev/null 2>&1 || true
systemctl restart systemd-networkd
systemctl restart hostapd
systemctl restart dnsmasq-hotspot
echo "热点已启动: SSID=$SSID  密码=$PSK  网关=192.168.4.1"
