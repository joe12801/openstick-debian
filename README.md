# openstick-debian

适用于两款 MSM8916 随身 WiFi 的 **Debian 13 (trixie) 完整可刷写镜像**（按机型分两个 Release，**不能混刷**）：

- **UFI003 / UFI001C**（dtb `msm8916-thwc-ufi001c`）→ [`v6.12.1-openstick`](https://github.com/joe12801/openstick-debian/releases/tag/v6.12.1-openstick)
- **JZ01-45-V33**（dtb `msm8916-jz01-45-v33.dtb`）→ [`v6.12.1-jz01-openstick`](https://github.com/joe12801/openstick-debian/releases/tag/v6.12.1-jz01-openstick)

基于社区 OpenStick-Builder 镜像重新打包，已把 WiFi / Modem 固件、ext4 修复、内核模块索引修复、首次启动自动扩容、hostapd 热点全部内置，刷完即用，无需再手动拷固件或修文件系统。6.12.1 已在 UFI003 与 JZ01-45-V33 实机冷启动验证：USB 网卡（192.168.5.1）与热点（Openstick / openstick，192.168.4.1）均自动出现，无失败服务。

> 注意：GitHub 仓库名不允许括号，故仓库名为 `openstick-debian`（即 openstick(随身WIFI)-debian）。

## UFI003 版：v6.12.1（`v6.12.1-openstick`）

| 项目 | 内容 |
|---|---|
| 系统 | Debian 13.8 (trixie) arm64，主机名 `openstick-debian` |
| 内核 | **`6.12.1-msm8916`**（postmarketOS v26.12 r7 主线内核，extlinux 启动） |
| 引导 | lk2nd（`aboot.mbn`）+ extlinux（`/boot/extlinux/extlinux.conf`，fdt 指向 `msm8916-thwc-ufi001c.dtb`；boot 分区 ext2 **1K 块**，含 5 块板 dtb） |
| 分区 | 沿用设备原 GPT（**不要刷 gpt_both0.bin**），rootfs = `/dev/mmcblk0p14` |
| 默认账号 | `user` / 密码 `1`（sudo 免密；SSH 与串口控制台，首次登录后请 `passwd` 改掉） |
| USB 网卡 | `usb0` = `192.168.5.1/24`（NetworkManager 共享，PC 自动获取 `192.168.5.242`），`ssh user@192.168.5.1`；`gt` + `usb-gadget.service` 提供 RNDIS |
| WiFi 热点 | **默认开启**：SSID `Openstick` / 密码 `openstick` / 网关 `192.168.4.1/24`（hostapd + systemd-networkd + dnsmasq），`ssh user@192.168.4.1` |
| 固件 | 已内置 `/usr/lib/firmware`（`wcnss.*` WiFi、`modem.*`/`mba.mbn` Modem、`wlan/prima/WCNSS_qcom_wlan_nv.bin` 校准数据、`qcom/venus-1.8` 等，共 76 个文件，约 47MB） |
| 根分区 | 镜像 1.5GiB（可用约 1.1G），**首次启动自动 `resize2fs` 扩满 eMMC**（约 3.3G，可用 2.7G） |

### UFI003 版相对上游镜像的改动

1. **修复 ext4 损坏**：上游镜像 group 0 的 inode bitmap 与校验和不一致（12482 个 inode 被标成空闲），直接刷会导致根分区只能只读挂载（`ext4_validate_inode_bitmap` 报错）。本镜像已用 `e2fsck -fy` 修复，e2fsck 检查全绿，开机即 `rw`。
2. **内置 WiFi / Modem 固件**：上游镜像 `/usr/lib/firmware` 是空的（只有空的 `msm-firmware-loader` 目录），刷完 `wlan0`/`wwan0` 都不出现。现已把原机 Debian 11 备份里的高通固件（47MB，76 个文件）写入 `/usr/lib/firmware`，开机即可识别 WiFi 与 Modem。
3. **首次启动自动扩容**：内置 `grow-rootfs.service`（`/etc/systemd/system/grow-rootfs.service`，已 enable），首次启动执行 `resize2fs /dev/mmcblk0p14` 并打标记 `/var/lib/growroot.done`，之后不再重复执行。
4. **默认开启 WiFi 热点（hostapd 方案）**：上游用 NetworkManager 的 AP 模式（底层 wpa_supplicant 2.10），在 wcn36xx 上会报 `nl80211: key setting validation failed`（WPA2 失败，已知 wpa 2.10 bug），因此改为 `hostapd` + `systemd-networkd` + `dnsmasq`：
   - `wlan0` 已设为 NetworkManager unmanaged（`/etc/NetworkManager/conf.d/99-unmanage-wlan0.conf`）
   - `/etc/hostapd/hostapd.conf`、`/etc/systemd/network/10-wlan0.network`、`/etc/dnsmasq.d/hotspot.conf`、`dnsmasq-hotspot.service` 均已写入并 enable
   - 改 SSID/密码：`sudo bash /usr/local/sbin/openstick-hotspot.sh 新SSID 新密码`（脚本也在本仓库 `scripts/` 下）
5. **修复内核模块索引（实测关键）**：上游镜像 `/lib/modules/6.12.1-msm8916/` 里 `modules.alias` 是空文件、`modules.dep` 没有任何依赖，kmod 无法按 modalias 自动加载模块——开机后 `qcom_wcnss_pil` / `wcn36xx` / `usb_f_rndis` 等都不会加载，表现为 **没有 USB RNDIS 网卡（`gt` 报 `USBG_ERROR_NOT_FOUND`）、没有 `wlan0`、hostapd 无法启动**，但系统本身其实已经正常引导（根分区也已扩容）。本镜像用设备端 `depmod -a 6.12.1-msm8916` 原生重新生成了全部索引（`.bin` + 文本），并加入 `openstick-depmod.service` 兜底、`/etc/modules-load.d/openstick-wifi.conf` 预加载 `qcom_wcnss_pil` / `wcn36xx`。
6. **boot 分区重建为 1K 块 ext2**：上游 `boot.img` 为 4K 块 ext2，已按 `v13.8-openstick`（6.6）相同的参数重建为 **1K 块 ext2**（文件内容逐一校验一致），实测可稳定引导 6.12.1 内核。
7. **保留上游 builder 其余配置**：`usb` / `lte` 的 NetworkManager 连接、`dns=dnsmasq`、usb0 的 udev 规则、ModemManager / rmtfs / qrtr-tools / wireguard-tools 等。

### UFI003 下载

镜像较大，放在 **Releases** 里。当前为 [`v6.12.1-openstick`](https://github.com/joe12801/openstick-debian/releases/tag/v6.12.1-openstick)（旧版 `v13.8-openstick` 使用 6.6.0 内核，仍保留可下）。JZ01 请跳到下方 [JZ01-45-V33 专用版](#jz01-45-v33-专用版v6121-jz01-openstick)。

### 方式一：下载完整 ZIP 包（推荐，一个包搞定）

| 文件 | 说明 |
|---|---|
| **`openstick-debian-13.8-6.12.1-ufi003.zip`**（约 163MB） | 解压即刷的完整包：`rootfs.img`、`boot.img`（标准 raw 镜像）+ `aboot.mbn` / `hyp.mbn` / `rpm.mbn` / `sbl1.mbn` / `tz.mbn` + 一键刷写脚本 `flash.py` / `flash-edl.bat`（Windows）/ `flash-edl.sh`（Linux、macOS、WSL）+ `README.txt` + `sha256sums.txt` |

### 方式二：按需单独下载（内容与 ZIP 内一致，位于同一 Release）

| 文件 | 说明 |
|---|---|
| `rootfs.bin` | 根文件系统（Android sparse 格式，约 375MB），已含固件与全部改动 |
| `boot.bin` | 启动分区（Android sparse 格式） |
| `aboot.mbn` | lk2nd 引导（必须刷） |
| `hyp.mbn` / `rpm.mbn` / `sbl1.mbn` / `tz.mbn` | 原厂引导链固件（可刷可不刷） |
| `gpt_both0.bin` | 分区表模板，**仅供备份参考，不要刷写**（ZIP 包内不含此文件） |
| `sha256sums.txt` | 校验和 |

> **`.img` 和 `.bin` 有什么区别？** 只是封装不同、内容完全一样：
> - `.img` = 标准 raw 磁盘镜像（与 Armbian / 树莓派 `.img` 相同），可 `dd`、可 `mount -o loop` 直接挂载检查、可 `simg2img` 与 sparse 互转，**通用性最好**；
> - `.bin` = Android sparse 稀疏格式（只存非零块，体积小）；
> - 两者 `edl w` 都直接支持（edl 内置 `QCSparse` 解析），刷写效果完全一致。刷机只认分区名，文件叫 `.img` 还是 `.bin` 无所谓。

## UFI003 刷机步骤（EDL / 9008）

> 刷机有风险，请先按「备份」步骤保存原分区，尤其是 `modemst1/modemst2/fsg/fsc`（含基带校准/IMEI）。

### 1. 进入 9008 模式
设备断电后按住按键插入 USB（或短接进入 EDL），电脑出现 `Qualcomm HS-USB QDLoader 9008`。
- Linux：一般免驱；Windows 需用 [Zadig](https://zadig.akeo.ie/) 把 `05C6:9008` 的驱动换成 **WinUSB**（不要用 `qcusbser`）。

### 2. 刷机工具
**推荐 [bkerler/edl](https://github.com/bkerler/edl)**（命令行，Windows / Linux / macOS 通用，本镜像就是用它刷入的）。不需要提前安装：包里的 `flash.py` 首次运行会自动克隆 edl、安装 pip 依赖，并自动下载本机 HWID `007050e100000000` 对应的 firehose loader（`Loaders/cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin`）。

其他工具说明：
- `pip install edlclient` 安装后自带 `edl` 命令，等价可用；
- **QFIL** 等高通官方 GUI 也能刷，但需要 rawprogram/patch XML 且容易选错分区，本镜像未提供 XML，**不推荐**；
- **balenaEtcher / Rufus / dd** 只适合把 `.img` 写到 SD 卡/U 盘整盘，不适用于本设备的 eMMC 分区，别用错。

### 3. 备份（强烈建议，只需一次）
```bash
LDR=Loaders/cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin
mkdir -p backup
python edl.py printgpt --loader=$LDR
for p in boot aboot modemst1 modemst2 fsg fsc cdt devinfo; do
  python edl.py r $p backup/$p.bin --loader=$LDR
done
```

### 4. 一键刷入（推荐）
下载 `openstick-debian-13.8-6.12.1-ufi003.zip` 解压，目录内有 `aboot.mbn`、`boot.img`、`rootfs.img`、`flash.py`、`flash-edl.bat`、`flash-edl.sh`、`sha256sums.txt`：

```bash
# Windows：双击 flash-edl.bat，或命令行执行
python flash.py

# Linux / macOS / WSL
chmod +x flash-edl.sh && ./flash-edl.sh .      # 或 python3 flash.py
```

脚本流程：校验 `sha256sums.txt` → 自动准备 edl 与 loader（没有则自动克隆/下载）→ `printgpt` 确认 9008 连接并保存 `gpt_before.txt` → 写 `aboot` → 写 `boot` → 写 `rootfs` → `reset`。
自动识别 `rootfs.img` / `rootfs.bin`（`.gz` 自动解压）。常用选项：`--dry-run`（只检查不刷）、`-y`（不询问）、`--edl` / `--loader`（手动指定）、`--no-install`（禁止自动安装）。

**手动刷写（不用脚本）**：
```bash
python edl.py printgpt --loader=$LDR
python edl.py w aboot  aboot.mbn  --loader=$LDR
python edl.py w boot   boot.img   --loader=$LDR
python edl.py w rootfs rootfs.img --loader=$LDR
python edl.py reset --loader=$LDR
```
单独下载 sparse 版则把 `boot.img` / `rootfs.img` 换成 `boot.bin` / `rootfs.bin`。顺序固定：`aboot → boot → rootfs → reset`。

### 5. 首次启动
1. 等待约 1 分钟，PC 出现新 USB 网卡（RNDIS），本机 IP 应为 `192.168.5.242`，设备为 `192.168.5.1`。
2. `ssh user@192.168.5.1`，密码 `1`。
3. 检查：`ip -br addr`（应看到 `usb0`、`wlan0`）、`df -h /`（首次启动后自动扩到约 3.3G）、`systemctl status hostapd dnsmasq-hotspot`。
4. 手机/电脑搜 `Openstick`（密码 `openstick`）连热点，即可 `ssh user@192.168.4.1`。
5. 修改密码：`passwd`。

## WiFi 热点（两款通用）

**已默认开启**（hostapd + systemd-networkd + dnsmasq），SSID `Openstick` / 密码 `openstick` / 网关 `192.168.4.1`，DHCP 池 `192.168.4.10~200`。

改 SSID 或密码：
```bash
sudo bash /usr/local/sbin/openstick-hotspot.sh MySSID MyPass
```
脚本会重写 `/etc/hostapd/hostapd.conf` 等配置并重启 hostapd / dnsmasq-hotspot。

> 为什么用 hostapd 而不是 NetworkManager 热点：wpa_supplicant 2.10 在 wcn36xx 的 AP 模式下会报 `nl80211: key setting validation failed`（无密码 AP 正常，WPA2/WPA3 均失败，Ubuntu #1972790 / 树莓派内核 #7247 同款问题）；hostapd 2.10-24+deb13u2 正常。上游自带的 `hotspot.nmconnection` 仍保留在 `/etc/NetworkManager/system-connections/`，但 `wlan0` 已设为 NM unmanaged，不会冲突。

## JZ01-45-V33 专用版（`v6.12.1-jz01-openstick`）

JZ01-45-V33 / JZ01-45-V32（DTB `msm8916-jz01-45-v33.dtb`）原厂是 Android 分区布局，**不能**沿用 UFI003 的刷法，必须刷入 JZ01 专用 GPT 分区表（lk2nd 写 GPT 时会全盘擦除 eMMC 并把 rootfs 扩到盘尾）。对应 Release：[`v6.12.1-jz01-openstick`](https://github.com/joe12801/openstick-debian/releases/tag/v6.12.1-jz01-openstick)

| 项目 | 内容 |
|---|---|
| 完整包 | **`openstick-debian-13.8-6.12.1-jz01.zip`**（约 163MB）：`rootfs.img`、`boot.img`、`gpt_both0.bin`、`aboot.mbn`（lk2nd 测试签名）、`hyp.mbn`（qhypstub 测试签名）、`rpm.mbn` / `sbl1.mbn` / `tz.mbn`、`fastboot.exe`（Windows）、`flash.py` / `flash-edl.bat` / `flash-edl.sh`、`README.txt`、`sha256sums.txt` |
| 单独下载 | `rootfs.bin`、`boot.bin`（sparse）、`gpt_both0.bin`、`aboot.mbn`、`hyp.mbn`、`rpm.mbn`、`sbl1.mbn`、`tz.mbn`、`sha256sums.txt` |
| 镜像内容 | 与 UFI003 版相同的修复：ext4 修复、内置 76 个 WiFi/Modem 固件、自动扩容、hostapd 热点（Openstick / openstick）、模块索引修复、1K 块 boot ext2；extlinux fdt 指向 `msm8916-jz01-45-v33.dtb` |
| 分区布局 | JZ01 专用 GPT：`fsc / fsg / modem / modemst1 / modemst2 / persist / sec / hyp / rpm / sbl1 / tz / aboot / boot / rootfs`（rootfs 为最后一个分区） |
| 自动备份 | `flash.py` 刷 GPT 前先通过 9008 备份原机 `sec/fsc/fsg/modemst1/modemst2/persist/modem` 到 `backup/`，刷完 GPT 后自动恢复；已存在的备份不会被覆盖；加 `--full-backup` 可额外整盘备份 `orig_fw.bin`（3.87GB），之后可 `edl wf backup/orig_fw.bin` 恢复原厂 |

刷机步骤（9008 → fastboot 两段，全部由 `flash.py` 自动完成）：

1. 按住按键插入 USB 进入 9008 模式（Windows 首次用 Zadig 把 05C6:9008 换成 WinUSB）。
2. 解压 `openstick-debian-13.8-6.12.1-jz01.zip` 后运行：
   - Windows：双击 `flash-edl.bat`（包内自带 `fastboot.exe`）
   - Linux / macOS / WSL：先装 `fastboot`（`sudo apt install fastboot` / `brew install android-platform-tools`），再 `chmod +x flash-edl.sh && ./flash-edl.sh .`
3. 脚本流程：`printgpt` 保存原分区表 → 备份原机关键分区 → EDL 写 `aboot`(lk2nd) 并清空 `boot` → reset 进入 fastboot → `fastboot flash partition gpt_both0.bin` → 刷 `aboot / hyp / rpm / sbl1 / tz / boot / rootfs` → 恢复原机 `sec/fsc/fsg/modemst1/modemst2/persist/modem` → `fastboot reboot`。
4. 首次启动约 1 分钟：USB 网卡 `192.168.5.1`（`ssh user@192.168.5.1`，密码 `1`）、热点 `Openstick` / `openstick`（网关 `192.168.4.1`）、根分区自动扩到约 3.4G。

实机验证（JZ01-45-V33，2026-12-21）：Debian 13 trixie，内核 `6.12.1-msm8916`，rootfs 3.4G（2.8G 可用），`usb0` 192.168.5.1 RNDIS + SSH 正常，`wlan0` 192.168.4.1 hostapd AP 正常（SSID Openstick），`hostapd` / `dnsmasq-hotspot` / `openstick-depmod` / `grow-rootfs` 全部 active，`systemctl --failed` 为 0。

详细说明与手动刷写步骤见包内 `README.txt`。

## 版本历史

| Release | 机型 | 内核 | Debian | 说明 |
|---|---|---|---|---|
| `v6.12.1-jz01-openstick`（最新） | JZ01-45-V33 | 6.12.1-msm8916 | 13.8 | JZ01 专用版：同一套 6.12.1 修复（ext4/固件/扩容/热点/模块索引/1K boot）+ JZ01 dtb `msm8916-jz01-45-v33.dtb` + JZ01 专用 GPT + 测试签名 lk2nd/qhypstub；一键脚本自动备份并恢复原机 OEM 分区；**已在 JZ01-45-V33 实机验证 USB 网卡 + 热点 + 扩容** |
| `v6.12.1-openstick`（r2 修复） | UFI003 | 6.12.1-msm8916 | 13.8 | OpenStick-Builder 上游更新内核到 postmarketOS v26.12 后重编；rootfs 重建并自带 NM 连接（hotspot/usb/lte）与 `gt` USB gadget；同样做了 ext4 修复 + 固件注入 + 自动扩容 + hostapd 热点默认开启；**r2 追加修复上游空 `modules.alias` / 无依赖 `modules.dep` 导致 USB 网卡与 WiFi 不出来的问题（重新 depmod 并内嵌索引），boot.img 重建为 1K 块 ext2；已在 UFI003 实机冷启动验证 USB 网卡 + 热点正常** |
| `v13.8-openstick` | UFI003 | 6.6.0-msm8916 | 13.8 | 上一版（厂商 13.8 包 + 同样修复），保留可用 |

## 其他说明

- **时间**：设备无 RTC，断电后时间会回到 1970；联网后 `systemd-timesyncd` 会自动校准。离线使用建议 `apt install fake-hwclock`。
- **4G**：ModemManager 默认启用（`lte.nmconnection` 已预置 `apn=internet`），但未配置拨号与 NAT；不用 4G 可 `sudo systemctl disable --now ModemManager` 省内存。
- **固件来源**：`/usr/lib/firmware` 下的高通固件来自原机备份（二进制 blob，与内核版本无关，无需编译）；版权归高通/原厂所有，本仓库仅用于设备恢复与研究，请勿商用。
- **刷机风险自负**：务必保留自己的 `modemst1/modemst2/fsg` 等备份。**UFI003 不要刷 `gpt_both0.bin`**；JZ01 必须用本包内 JZ01 专用 `gpt_both0.bin`（选了 `--full-backup` 时整盘备份可用于原厂恢复）。

## 文件校验

- ZIP 包内附 `sha256sums.txt`，解压后可执行 `sha256sum -c sha256sums.txt` 校验各文件；
- 单独下载的 sparse 文件见 Release 中的 `sha256sums.txt`；
- `openstick-debian-13.8-6.12.1-ufi003.zip` 的 SHA-256：`28164dbb0409cb2c81569b89ac9c4d8cf968658c24b0957e6a19f0a09d842c1a`
- `openstick-debian-13.8-6.12.1-jz01.zip` 的 SHA-256：`74ee7b650071f063c738c0e4139608aa00824a41a6290e45c1fcd9f3d823bb1b`
