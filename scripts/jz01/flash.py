#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Openstick JZ01-45-V33 (MSM8916) Debian 13.8 一键刷写脚本

适用设备: JZ01-45-V33 / JZ01-45-V32（DTB msm8916-jz01-45-v33.dtb）
注意:    JZ01 与原厂 Android 分区布局不同，必须刷入专用 GPT (gpt_both0.bin)；
         lk2nd 写 GPT 时会全盘擦除 eMMC，因此本脚本在刷写前会自动备份原机
         关键分区（sec/fsc/fsg/modemst1/modemst2/persist/modem），并在刷完
         GPT 后恢复。可选 --full-backup 额外备份整盘 orig_fw.bin（约 3.87GB）。

用法:
    python flash.py [镜像目录] [选项]

镜像目录默认是脚本所在目录（或当前目录），需包含:
    aboot.mbn  hyp.mbn  rpm.mbn  sbl1.mbn  tz.mbn  gpt_both0.bin
    boot.img / boot.bin        （启动分区，raw 或 Android sparse）
    rootfs.img / rootfs.bin    （根文件系统，raw 或 Android sparse）
脚本目录另需 fastboot（Windows 已随包附带 fastboot.exe；Linux/macOS 用系统 fastboot）。

选项:
    --edl PATH       edl.py 路径 / edl 所在目录 / edl 命令（默认自动查找，找不到则克隆 bkerler/edl）
    --loader PATH    firehose loader 文件（默认用 edl 自带的 cyanogen loader）
    --fastboot PATH  指定 fastboot 可执行文件
    --backup-dir DIR 原机分区备份目录（默认 ./jz01-backup）
    --full-backup    额外整盘备份 orig_fw.bin（3.87GB，较慢，可用于完整恢复原厂）
    -y, --yes        不询问，直接开始刷写
    --force          sha256 校验不通过也继续（不推荐）
    --no-install     缺少 edl 时不自动克隆 / 安装依赖
    --dry-run        只检查文件、校验和与工具，不连接设备、不刷写

依赖: Python 3.10+；首次自动安装 edl 时需要 git 与 pip；fastboot（Linux: apt install fastboot）。
"""
import argparse
import gzip
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_LOADER_REL = "Loaders/cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin"
LOADER_URLS = [
    ("https://api.github.com/repos/bkerler/Loaders/contents/cyanogen/"
     "007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin?ref=main", {"Accept": "application/vnd.github.raw"}),
    ("https://raw.githubusercontent.com/bkerler/Loaders/main/"
     "cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin", {}),
    ("https://github.com/bkerler/Loaders/raw/main/"
     "cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin", {}),
]
EDL_REPO = "https://github.com/bkerler/edl.git"
HERE = Path(__file__).resolve().parent

# 刷前需备份、刷后需恢复的原机关键分区（顺序固定）
OEM_PARTS = ["sec", "fsc", "fsg", "modemst1", "modemst2", "persist", "modem"]


def say(*a):
    print(*a, flush=True)


def die(msg, code=1):
    print("\n[错误] " + msg, flush=True)
    sys.exit(code)


def human(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.1f}{u}" if u != "B" else f"{n}B"
        n /= 1024.0
    return f"{n:.1f}GB"


def sha256_file(path, bufsize=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(bufsize)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def gunzip_file(src, dst):
    say(f"==> 解压 {src.name} -> {dst.name} ...")
    with gzip.open(src, "rb") as fi, open(dst, "wb") as fo:
        while True:
            b = fi.read(1 << 22)
            if not b:
                break
            fo.write(b)
    say(f"    完成，{human(dst.stat().st_size)}")


def find_image(d, base):
    """返回 (path, kind)；kind 为 'raw' 或 'sparse'。优先 .img，其次 .bin，最后 .gz。"""
    for ext, kind in ((".img", "raw"), (".bin", "sparse"), (".img.gz", "raw"), (".bin.gz", "sparse")):
        p = d / (base + ext)
        if p.is_file():
            if ext.endswith(".gz"):
                out = d / (base + (".img" if kind == "raw" else ".bin"))
                if not out.exists() or out.stat().st_size == 0:
                    gunzip_file(p, out)
                else:
                    say(f"==> 使用已解压的 {out.name}")
                return out, kind
            return p, kind
    return None, None


def verify_sums(d, files):
    """若目录内有 sha256sums.txt，则校验其中列出的文件。返回 (ok, checked)。"""
    sf = d / "sha256sums.txt"
    if not sf.is_file():
        say("==> 未找到 sha256sums.txt，跳过校验")
        return True, 0
    want = {}
    for line in sf.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        h, name = parts[0].lower(), parts[1].strip().lstrip("*")
        want[Path(name).name] = h
    ok, checked = True, 0
    for f in files:
        h = want.get(f.name)
        if not h:
            continue
        say(f"==> 校验 {f.name} ({human(f.stat().st_size)}) ...")
        got = sha256_file(f)
        checked += 1
        if got == h:
            say("    OK")
        else:
            say(f"    不匹配! 期望 {h}\n            实际 {got}")
            ok = False
    if checked == 0:
        say("==> sha256sums.txt 中没有匹配当前文件的条目，跳过校验")
    return ok, checked


def patch_edl(edl_dir):
    """修正 bkerler/edl 在 Windows 上的两个已知小问题（仅在发现问题时修改）。"""
    link = edl_dir / "edlclient" / "edl.py"
    root = edl_dir / "edl.py"
    try:
        if link.is_file() and link.stat().st_size < 512 and root.is_file():
            txt = link.read_text(encoding="utf-8", errors="ignore").strip()
            if txt.startswith("..") or "edl.py" in txt and "def " not in txt:
                shutil.copyfile(root, link)
                say("==> 已修正 edlclient/edl.py（符号链接在 Windows 上失效）")
    except OSError:
        pass
    sl = edl_dir / "edlclient" / "Library" / "Connection" / "seriallib.py"
    try:
        if sl.is_file():
            txt = sl.read_text(encoding="utf-8")
            use = txt.find("termios: ModuleType")
            imp = txt.find("from types import ModuleType")
            if use != -1 and (imp == -1 or imp > use):
                txt = txt.replace("import sys\n", "import sys\nfrom types import ModuleType\n", 1)
                sl.write_text(txt, encoding="utf-8")
                say("==> 已修正 seriallib.py（补充 ModuleType 导入）")
    except OSError:
        pass


def ensure_edl(args, img_dir):
    """返回 (edl_cmd_prefix:list, edl_dir:Path|None)。"""
    def from_path(p):
        p = Path(p).expanduser()
        if p.is_dir():
            if (p / "edl.py").is_file():
                patch_edl(p)
                return [sys.executable, str(p / "edl.py")], p.resolve()
            return None
        if p.is_file():
            if p.suffix.lower() == ".py":
                return [sys.executable, str(p.resolve())], p.resolve().parent
            return [str(p.resolve())], None
        return None

    if args.edl:
        r = from_path(args.edl)
        if r:
            return r
        w = shutil.which(args.edl)
        if w:
            return [w], None
        die(f"--edl 指定的路径不存在: {args.edl}")

    for env in ("EDL", "EDL_DIR"):
        if os.environ.get(env):
            r = from_path(os.environ[env])
            if r:
                return r

    for cand in (img_dir / "edl", HERE / "edl", Path.cwd() / "edl"):
        if (cand / "edl.py").is_file():
            return [sys.executable, str(cand / "edl.py")], cand.resolve()

    w = shutil.which("edl")
    if w:
        return [w], None

    if args.no_install:
        die("未找到 edl 工具（--no-install 已禁止自动安装）。\n"
            "请先执行: git clone https://github.com/bkerler/edl && pip install -r edl/requirements.txt\n"
            "然后用 --edl 指定其目录，例如: --edl ./edl")

    target = Path.cwd() / "edl"
    if not (target / "edl.py").is_file():
        if not shutil.which("git"):
            die("未找到 git，无法自动下载 edl。请手动克隆 https://github.com/bkerler/edl 后用 --edl 指定。")
        say(f"==> 未找到 edl 工具，正在克隆 {EDL_REPO} 到 {target} ...")
        rc = subprocess.run(["git", "clone", "--depth", "1", EDL_REPO, str(target)]).returncode
        if rc != 0:
            die("git clone 失败，请检查网络后重试，或手动安装 edl。")
    if not args.no_install:
        say("==> 安装 edl 依赖（pip install -r requirements.txt）...")
        rc = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt"],
                            cwd=str(target)).returncode
        if rc != 0:
            say("[警告] 依赖安装未成功，稍后运行 edl 若缺模块，请手动执行: pip install -r edl/requirements.txt")
    patch_edl(target)
    return [sys.executable, str(target / "edl.py")], target.resolve()


def download_loader(dst):
    import urllib.request
    dst.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for url, hdr in LOADER_URLS:
        try:
            say(f"==> 下载 firehose loader: {url.split('/')[2]} ...")
            req = urllib.request.Request(url, headers={"User-Agent": "openstick-flash", **hdr})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            if len(data) < 4096:
                raise ValueError(f"返回内容过小 ({len(data)} bytes)")
            dst.write_bytes(data)
            return True
        except Exception as e:  # noqa: BLE001
            last = e
            say(f"    失败: {e}")
    say(f"[警告] 自动下载 loader 失败: {last}")
    return False


def resolve_loader(args, edl_dir):
    if args.loader:
        p = Path(args.loader).expanduser().resolve()
        if not p.is_file():
            die(f"--loader 指定的文件不存在: {p}")
        return p
    if edl_dir is not None:
        p = edl_dir / DEFAULT_LOADER_REL
        if p.is_file():
            return p
    base = edl_dir if edl_dir is not None else Path.cwd()
    dst = base / DEFAULT_LOADER_REL
    if download_loader(dst):
        return dst
    die("找不到 firehose loader，自动下载也失败了。\n"
        "请手动下载后通过 --loader 指定:\n"
        f"  https://github.com/bkerler/Loaders/blob/main/cyanogen/{Path(DEFAULT_LOADER_REL).name}")


def resolve_fastboot(args):
    if args.fastboot:
        p = Path(args.fastboot).expanduser()
        if p.is_file():
            return str(p.resolve())
        w = shutil.which(args.fastboot)
        if w:
            return w
        die(f"--fastboot 指定的路径不存在: {args.fastboot}")
    if os.name == "nt":
        for cand in (HERE / "fastboot.exe", Path.cwd() / "fastboot.exe"):
            if cand.is_file():
                return str(cand)
    w = shutil.which("fastboot")
    if w:
        return w
    if os.name != "nt":
        die("未找到 fastboot。请先安装：Ubuntu/Debian 执行 sudo apt install fastboot；macOS 执行 brew install android-platform-tools。\n"
            "或用 --fastboot 指定 fastboot 路径。")
    die("未找到 fastboot（fastboot.exe 应与 flash.py 放在同一目录）。")


def edl_run(edl_cmd, ldr, args, desc=None, check=True, timeout=None):
    """运行一条 edl 命令；check=True 时非零返回码直接报错退出。"""
    if desc:
        say(f"==> {desc}")
    cmd = edl_cmd + args + [ldr]
    try:
        r = subprocess.run(cmd, timeout=timeout)
    except subprocess.TimeoutExpired:
        if check:
            die(f"edl 命令超时: {' '.join(args)}")
        return 1
    if check and r.returncode != 0:
        die(f"edl 命令失败（返回码 {r.returncode}）: edl {' '.join(args)}")
    return r.returncode


def fb_devices(fastboot):
    """返回当前 fastboot 设备列表；未检测到返回空字符串。"""
    try:
        r = subprocess.run([fastboot, "devices"], capture_output=True, text=True, errors="replace", timeout=30)
    except Exception:  # noqa: BLE001
        return ""
    return (r.stdout or "").strip()


def wait_fastboot(fastboot, timeout=90, desc="等待设备进入 fastboot"):
    say(f"==> {desc} ...")
    t0 = time.time()
    while time.time() - t0 < timeout:
        out = fb_devices(fastboot)
        if out:
            say(f"    fastboot 设备已连接: {out.splitlines()[0]}")
            return True
        time.sleep(1.0)
    return False


def fb_flash(fastboot, part, path, desc):
    say(f"==> fastboot flash {part} <- {path.name}  ({desc})")
    r = subprocess.run([fastboot, "flash", part, str(path)])
    if r.returncode != 0:
        die(f"fastboot flash {part} 失败（返回码 {r.returncode}）。\n"
            "设备仍应处于 fastboot 模式，修复问题后可重新执行脚本（已存在的备份不会覆盖）。")
    say("    OK")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Openstick JZ01-45-V33 (MSM8916) Debian 13.8 一键刷写脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir", nargs="?", default=None, help="镜像目录（默认：脚本所在目录，其次当前目录）")
    ap.add_argument("--edl", help="edl.py 路径 / edl 所在目录 / edl 命令")
    ap.add_argument("--loader", help="firehose loader 文件")
    ap.add_argument("--fastboot", help="fastboot 可执行文件路径")
    ap.add_argument("--backup-dir", default=None, help="原机分区备份目录（默认 ./jz01-backup）")
    ap.add_argument("--full-backup", action="store_true", help="额外整盘备份 orig_fw.bin（约 3.87GB）")
    ap.add_argument("-y", "--yes", action="store_true", help="不询问，直接刷写")
    ap.add_argument("--force", action="store_true", help="sha256 校验不通过也继续")
    ap.add_argument("--no-install", action="store_true", help="缺少 edl 时不自动克隆/安装")
    ap.add_argument("--dry-run", action="store_true", help="只检查环境与文件，不刷写")
    args = ap.parse_args(argv)

    # 定位镜像目录（含 gpt_both0.bin 的目录）
    def is_img_dir(p):
        return (p / "gpt_both0.bin").is_file() and (p / "aboot.mbn").is_file()

    if args.dir:
        img_dir = Path(args.dir).expanduser().resolve()
    elif is_img_dir(HERE):
        img_dir = HERE
    elif is_img_dir(Path.cwd()):
        img_dir = Path.cwd()
    else:
        img_dir = HERE if (HERE / "aboot.mbn").is_file() else Path.cwd()
    if not img_dir.is_dir():
        die(f"镜像目录不存在: {img_dir}")

    say(f"镜像目录: {img_dir}")

    # 查找包内文件
    need = ["gpt_both0.bin", "aboot.mbn", "hyp.mbn", "rpm.mbn", "sbl1.mbn", "tz.mbn"]
    missing = [n for n in need if not (img_dir / n).is_file()]
    boot, boot_kind = find_image(img_dir, "boot")
    rootfs, rootfs_kind = find_image(img_dir, "rootfs")
    if boot is None:
        missing.append("boot.img / boot.bin（或 .gz）")
    if rootfs is None:
        missing.append("rootfs.img / rootfs.bin（或 .gz）")
    if missing:
        die("缺少文件: " + "、".join(missing) + f"\n请确认目录 {img_dir} 是解压后的完整包。")

    aboot = img_dir / "aboot.mbn"
    hypf = img_dir / "hyp.mbn"
    gptf = img_dir / "gpt_both0.bin"
    say(f"  aboot   : {aboot.name} ({human(aboot.stat().st_size)})")
    say(f"  gpt     : {gptf.name} ({human(gptf.stat().st_size)})")
    say(f"  boot    : {boot.name} ({human(boot.stat().st_size)}, {boot_kind})")
    say(f"  rootfs  : {rootfs.name} ({human(rootfs.stat().st_size)}, {rootfs_kind})")

    # 校验 sha256
    check_files = [aboot, hypf, img_dir / "rpm.mbn", img_dir / "sbl1.mbn", img_dir / "tz.mbn", gptf, boot, rootfs]
    ok, checked = verify_sums(img_dir, check_files)
    if checked and not ok:
        if args.force:
            say("[警告] sha256 校验不通过，--force 已指定，继续。")
        else:
            die("sha256 校验不通过，镜像可能损坏或被修改。确认无误可加 --force 跳过校验。")

    # 准备 edl / loader / fastboot
    edl_cmd, edl_dir = ensure_edl(args, img_dir)
    loader = resolve_loader(args, edl_dir)
    fastboot = resolve_fastboot(args)
    say(f"==> edl      : {' '.join(edl_cmd)}")
    say(f"==> loader   : {loader}")
    say(f"==> fastboot : {fastboot}")

    backup_dir = Path(args.backup_dir).expanduser().resolve() if args.backup_dir else (Path.cwd() / "jz01-backup")
    say(f"==> 备份目录 : {backup_dir}")

    if args.dry_run:
        say("\n[dry-run] 检查通过，未连接设备、未刷写。去掉 --dry-run 即可开始刷机。")
        return 0

    # 确认
    say("\n即将刷写 JZ01（请确认设备已进入 9008 / EDL 模式，且电量/供电正常）：")
    say(f"  1) EDL 备份原机关键分区 -> {backup_dir}  （sec/fsc/fsg/modemst1/modemst2/persist/modem）")
    if args.full_backup:
        say("     并做整盘备份 orig_fw.bin（约 3.87GB，需数分钟）")
    say("  2) EDL 写入 aboot (lk2nd 测试签名) 并清空 boot，然后重启进入 fastboot")
    say("  3) fastboot 刷入 JZ01 专用 GPT（注意：会全盘擦除 eMMC，rootfs 扩展到盘尾）")
    say("  4) fastboot 刷入 aboot / hyp / rpm / sbl1 / tz / boot / rootfs")
    say("  5) fastboot 恢复原机 OEM 分区（sec/fsc/fsg/modemst1/modemst2/persist/modem）并重启")
    if not args.yes:
        try:
            ans = input("\n输入 y 回车继续，其他任意键取消: ").strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes"):
            say("已取消。")
            return 1

    LDR = f"--loader={loader}"

    # ================= 阶段 A：EDL =================
    say("\n==> [A1/4] 读取原机分区表（检查 9008 连接）...")
    r = subprocess.run(edl_cmd + ["printgpt", LDR], capture_output=True, text=True, errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    say(out.rstrip())
    low = out.lower()
    if r.returncode != 0 or "aboot" not in low or ("rootfs" not in low and "userdata" not in low):
        die("未检测到可用的 9008(EDL) 设备，或分区表读取失败。\n"
            "请检查:\n"
            "  1) 设备是否已进入 9008 模式：断电后按住按键插入 USB，Windows 设备管理器应出现\n"
            "     \"Qualcomm HS-USB QDLoader 9008\"\n"
            "  2) Windows 驱动是否为 WinUSB：用 Zadig 选中 05C6:9008，把驱动换成 WinUSB\n"
            "     （不要用 qcusbser 串口驱动，端口号 COMx 是不行的）\n"
            "  3) USB 线/接口是否正常，可换到 USB Hub 或另一个口后重新插拔再试\n"
            "  4) 若设备已在 9008，可查看上方 edl 输出中的具体报错。", code=2)
    try:
        (backup_dir).mkdir(parents=True, exist_ok=True)
        (backup_dir / "gpt_before.txt").write_text(out, encoding="utf-8", errors="replace")
        say(f"    分区表已保存到 {backup_dir / 'gpt_before.txt'}")
    except OSError:
        pass

    say("\n==> [A2/4] 备份原机关键分区（全盘擦除前必须先完成）...")
    backed = {}
    for part in OEM_PARTS:
        bp = backup_dir / f"{part}.bin"
        if bp.is_file() and bp.stat().st_size > 0:
            say(f"    已存在备份 {bp.name} ({bp.stat().st_size} B)，跳过（保留原备份）")
            backed[part] = bp
            continue
        say(f"    -> 读取 {part} ...")
        rc = subprocess.run(edl_cmd + ["r", part, str(bp), LDR]).returncode
        if rc != 0 or not bp.is_file() or bp.stat().st_size == 0:
            if bp.exists():
                try:
                    bp.unlink()
                except OSError:
                    pass
            die(f"备份原机分区 {part} 失败。为安全起见已中止，未做任何修改。\n"
                "请确认设备连接正常后重试；若原机分区名与预期不同，请核对 gpt_before.txt。")
        backed[part] = bp
    say("    原机关键分区备份完成: " + ", ".join(f"{p}({backed[p].stat().st_size}B)" for p in OEM_PARTS))

    if args.full_backup:
        full = backup_dir / "orig_fw.bin"
        if full.is_file() and full.stat().st_size > 100 * 1024 * 1024:
            say(f"    已存在整盘备份 orig_fw.bin ({full.stat().st_size} B)，跳过")
        else:
            say("    -> 整盘备份到 orig_fw.bin（约 3.87GB，请耐心等待数分钟）...")
            rc = subprocess.run(edl_cmd + ["rf", str(full), LDR]).returncode
            if rc != 0 or not full.is_file() or full.stat().st_size < 100 * 1024 * 1024:
                die("整盘备份失败。为安全起见已中止，未做任何修改。")
            say(f"    整盘备份完成: {full} ({full.stat().st_size} B)")

    say("\n==> [A3/4] 写入 aboot (lk2nd 测试签名) ...")
    edl_run(edl_cmd, LDR, ["w", "aboot", str(aboot)], check=True)

    say("\n==> [A4/4] 清空 boot 分区并复位进入 fastboot ...")
    zero = backup_dir / ".zero16m.tmp"
    try:
        with open(zero, "wb") as zf:
            zf.write(b"\0" * (16 * 1024 * 1024))
    except OSError as e:
        die(f"无法创建临时零文件: {e}")
    edl_run(edl_cmd, LDR, ["w", "boot", str(zero)], check=True)
    try:
        zero.unlink()
    except OSError:
        pass
    say("==> 复位设备（edl reset）...")
    try:
        subprocess.run(edl_cmd + ["reset", LDR], timeout=60)
    except subprocess.TimeoutExpired:
        pass

    if not wait_fastboot(fastboot, timeout=90, desc="等待设备进入 fastboot（lk2nd）"):
        die("等待 fastboot 设备超时（90 秒）。\n"
            "请检查:\n"
            "  1) 设备是否已重新枚举为 Android Bootloader Interface（VID_18D1&PID_D00D）\n"
            "  2) Windows 若显示未知设备，可拔插一次或安装 Android USB 驱动 / 用 Zadig 给 18D1:D00D 装 WinUSB\n"
            "  3) Linux 确认已安装 fastboot 且当前用户有 USB 权限（可加 sudo 运行）\n"
            "设备目前仍可重新进入 9008 模式重试；原机分区备份已保存在 " + str(backup_dir))

    # ================= 阶段 B：fastboot =================
    say("\n==> [B1/4] fastboot 刷入 JZ01 专用 GPT（全盘擦除，请勿断电）...")
    r = subprocess.run([fastboot, "flash", "partition", str(gptf)])
    if r.returncode != 0:
        die("刷入 GPT 失败。设备仍处于 fastboot 模式，可重试。")
    say("    GPT 已写入（lk2nd 已全盘擦除并将 rootfs 扩展到盘尾）")
    time.sleep(2)
    if not wait_fastboot(fastboot, timeout=30, desc="等待 lk2nd 重新读取分区表"):
        say("[警告] 未立即检测到 fastboot，继续尝试刷写 ...")

    say("\n==> [B2/4] fastboot 刷入引导链与固件 ...")
    fb_flash(fastboot, "aboot", aboot, "lk2nd 测试签名")
    fb_flash(fastboot, "hyp", hypf, "qhypstub 测试签名")
    fb_flash(fastboot, "rpm", img_dir / "rpm.mbn", "RPM 固件")
    fb_flash(fastboot, "sbl1", img_dir / "sbl1.mbn", "SBL1 引导")
    fb_flash(fastboot, "tz", img_dir / "tz.mbn", "TrustZone 固件")

    say("\n==> [B3/4] fastboot 刷入 boot 与 rootfs（rootfs 约 1.5GB，耗时数分钟，请勿拔线）...")
    fb_flash(fastboot, "boot", boot, "启动分区（extlinux + 内核 + dtb）")
    fb_flash(fastboot, "rootfs", rootfs, "Debian 13.8 根文件系统（约 1.6GB）")

    say("\n==> [B4/4] fastboot 恢复原机 OEM 分区 ...")
    for part in OEM_PARTS:
        fb_flash(fastboot, part, backed[part], f"恢复原机 {part}")

    say("\n==> fastboot reboot ...")
    r = subprocess.run([fastboot, "reboot"])
    if r.returncode != 0:
        say("[警告] fastboot reboot 返回非零，设备可能已自行重启。")

    say("\n==================================================")
    say("刷写完成！等待约 1 分钟设备启动：")
    say("  - PC 出现新 USB 网卡（RNDIS），本机获取 192.168.5.x，设备地址 192.168.5.1")
    say("  - SSH: ssh user@192.168.5.1  密码 1（首次登录后请 passwd 修改）")
    say("  - 检查扩容: df -h /  应看到约 3.4G")
    say("  - WiFi 热点默认开启: 连接 Openstick（密码 openstick），网关 192.168.4.1")
    say("  - 原机分区备份在: " + str(backup_dir))
    if args.full_backup:
        say("  - 恢复原厂（9008 模式）: edl wf " + str(backup_dir / "orig_fw.bin"))
    say("==================================================")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已中断。")
        sys.exit(130)
