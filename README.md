# openstick-debian

适用于 **UFI003（MSM8916 随身 WiFi / OpenStick，dtb: `msm8916-thwc-ufi001c`）** 的 **Debian 13 (trixie) 完整可刷写镜像**。

基于社区 Debian 13.8 镜像重新打包，已把 WiFi / Modem 固件、ext4 修复、首次启动自动扩容全部内置，刷完即用，无需再手动拷固件或修文件系统。

> 注意：GitHub 仓库名不允许括号，故仓库名为 `openstick-debian`（即 openstick(随身WIFI)-debian）。

## 镜像信息

| 项目 | 内容 |
|---|---|
| 系统 | Debian 13.8 (trixie) arm64，主机名 `openstick-debian` |
| 内核 | `6.6.0-msm8916`（含 msm8916 主线化补丁，extlinux 启动） |
| 引导 | lk2nd（`aboot.mbn`）+ extlinux（`/boot/extlinux/extlinux.conf`，fdt 指向 `msm8916-thwc-ufi001c.dtb`） |
| 分区 | 沿用设备原 GPT（**不要刷 gpt_both0.bin**），rootfs = `/dev/mmcblk0p14` |
| 默认账号 | `user` / 密码 `1`（SSH 与串口控制台，首次登录后请 `passwd` 改掉） |
| USB 网卡 | `usb0` = `192.168.5.1/24`，PC 自动获取 `192.168.5.242`，`ssh user@192.168.5.1` |
| 固件 | 已内置 `/usr/lib/firmware`（`wcnss.*` WiFi、`modem.*`/`mba.mbn` Modem、`wlan/prima/WCNSS_qcom_wlan_nv.bin` 校准数据、`qcom/venus-1.8` 等，共 76 个文件） |
| 根分区 | 镜像 1.5GiB（可用约 1.1G），**首次启动自动 `resize2fs` 扩满 eMMC**（约 3.3G，可用 2.7G） |

## 相对上游镜像的改动

1. **修复 ext4 损坏**：原镜像 group 0 的 inode bitmap 与校验和不一致，直接刷会导致根分区只能只读挂载（`ext4_validate_inode_bitmap` 报错）。本镜像已用 `e2fsck -fy` 修复，e2fsck 检查全绿，开机即 `rw`。
2. **内置 WiFi / Modem 固件**：原镜像 `/usr/lib/firmware` 是空的（只有空的 `msm-firmware-loader` 目录），刷完 `wlan0`/`wwan0` 都不出现。现已把原机 Debian 11 备份里的高通固件（47MB，76 个文件）写入 `/usr/lib/firmware`，开机即可识别 WiFi 与 Modem。
3. **首次启动自动扩容**：内置 `grow-rootfs.service`（`/etc/systemd/system/grow-rootfs.service`，已 enable），首次启动执行 `resize2fs /dev/mmcblk0p14` 并打标记 `/var/lib/growroot.done`，之后不再重复执行。
4. **附送热点脚本**：`/usr/local/sbin/openstick-hotspot.sh`（也在本仓库 `scripts/` 下），一键把 `wlan0` 配成 WPA2 热点（SSID `Openstick` / 密码 `openstick` / 网关 `192.168.4.1`）。

## 下载

镜像较大，放在 **Releases** 里：

| 文件 | 说明 |
|---|---|
| `rootfs.bin` | 根文件系统（Android sparse 格式，约 381MB），已含固件与全部改动 |
| `boot.bin` | 启动分区（含 `/extlinux/extlinux.conf`、`/vmlinuz`、`/dtbs`） |
| `aboot.mbn` | lk2nd 引导（新版，必须刷） |
| `hyp.mbn` / `rpm.mbn` / `sbl1.mbn` / `tz.mbn` | 原厂引导链固件（与原机一致，可刷可不刷） |
| `gpt_both0.bin` | 分区表模板，**仅供备份参考，不要刷写** |
| `sha256sums.txt` | 校验和 |

## 刷机步骤（EDL / 9008）

> 刷机有风险，请先按「备份」步骤保存原分区，尤其是 `modemst1/modemst2/fsg/fsc`（含基带校准/IMEI）。

### 1. 进入 9008 模式
设备断电后按住按键插入 USB（或短接进入 EDL），电脑出现 `Qualcomm HS-USB QDLoader 9008`。
- Linux：一般免驱；Windows 需用 [Zadig](https://zadig.akeo.ie/) 把 `05C6:9008` 的驱动换成 **WinUSB**（不要用 `qcusbser`）。

### 2. 准备 edl 工具
```bash
git clone https://github.com/bkerler/edl
cd edl && pip install -r requirements.txt
```
本机 HWID 为 `007050e100000000`，对应 loader：
`Loaders/cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin`

### 3. 备份（强烈建议，只需一次）
```bash
LDR=Loaders/cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin
mkdir -p backup
python edl.py printgpt --loader=$LDR
for p in boot aboot modemst1 modemst2 fsg fsc cdt devinfo; do
  python edl.py r $p backup/$p.bin --loader=$LDR
done
```

### 4. 刷入
把 Release 里的 `aboot.mbn` `boot.bin` `rootfs.bin` 放同一目录，然后（Linux / macOS / WSL）：
```bash
chmod +x scripts/flash-edl.sh
EDL="python /path/to/edl/edl.py" ./scripts/flash-edl.sh ./images
```
或手动执行：
```bash
python edl.py w aboot  aboot.mbn  --loader=$LDR
python edl.py w boot   boot.bin   --loader=$LDR
python edl.py w rootfs rootfs.bin --loader=$LDR
python edl.py reset --loader=$LDR
```
Windows 下把 `python edl.py` 换成对应命令即可，顺序一致：`aboot → boot → rootfs → reset`。

### 5. 首次启动
1. 等待约 1 分钟，PC 出现新 USB 网卡（RNDIS），本机 IP 应为 `192.168.5.242`，设备为 `192.168.5.1`。
2. `ssh user@192.168.5.1`，密码 `1`。
3. 检查：`ip -br addr`（应看到 `usb0`、`wlan0`）、`df -h /`（首次启动后自动扩到约 3.3G）。
4. 修改密码：`passwd`。

## 开启 WiFi 热点（可选）

```bash
sudo bash /usr/local/sbin/openstick-hotspot.sh            # 默认 SSID=Openstick 密码=openstick
sudo bash /usr/local/sbin/openstick-hotspot.sh MySSID MyPass
```
脚本会把 `wlan0` 从 NetworkManager 接管中排除，配置 hostapd（WPA2/CCMP，ch6）、`192.168.4.1/24`、dnsmasq DHCP（`.10~.200`）并启动服务。之后连 `Openstick` 即可 `ssh user@192.168.4.1`。

> 为什么用 hostapd：wpa_supplicant 2.10 在 wcn36xx 的 AP 模式下会报 `nl80211: key setting validation failed`，无密码 AP 正常但 WPA2 失败；hostapd 2.10-24+deb13u2 正常。

## 其他说明

- **时间**：设备无 RTC，断电后时间会回到 1970；联网后 `systemd-timesyncd` 会自动校准。离线使用建议 `apt install fake-hwclock`。
- **4G**：ModemManager 能识别 Modem/0，但测试机 SIM 卡状态为 `sim-missing`，未配置 LTE 拨号与 NAT；如需 4G 上网请插好 SIM 后自行配置 APN（`mmcli`/`nmcli`）。
- **固件来源**：`/usr/lib/firmware` 下的高通固件来自该设备原厂 Debian 11 分区的备份（二进制 blob，与内核版本无关，无需编译）；版权归高通/原厂所有，本仓库仅用于设备恢复与研究，请勿商用。
- **刷机风险自负**：务必保留自己的 `modemst1/modemst2/fsg` 等备份；不要刷 `gpt_both0.bin`。

## 文件校验

见 Release 中的 `sha256sums.txt`，刷前可执行 `sha256sum -c sha256sums.txt`。
