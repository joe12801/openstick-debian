#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Openstick UFI003 (MSM8916) Debian 13.8 一键刷写脚本（EDL / 9008 模式）

用法:
    python flash.py [镜像目录] [选项]

镜像目录默认是脚本所在目录（或当前目录），需包含 aboot.mbn，以及
    boot.img / rootfs.img   （标准 raw 镜像，可 .gz 压缩）
或  boot.bin / rootfs.bin   （Android sparse 镜像，可 .gz 压缩）
两者皆可，脚本自动识别；若目录内有 sha256sums.txt 会先校验文件。

选项:
    --edl PATH       edl.py 路径 / edl 所在目录 / edl 命令（默认自动查找，找不到则克隆 bkerler/edl）
    --loader PATH    firehose loader 文件（默认用 edl 自带的 cyanogen loader）
    -y, --yes        不询问，直接开始刷写
    --force          sha256 校验不通过也继续（不推荐）
    --no-install     缺少 edl 时不自动克隆 / 安装依赖
    --dry-run        只检查文件、校验和与工具，不连接设备、不刷写

依赖: Python 3.10+，git（仅首次自动安装 edl 时需要），以及 bkerler/edl 的 pip 依赖。
"""
import argparse
import gzip
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_LOADER_REL = "Loaders/cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin"
LOADER_URLS = [
    # GitHub API（国内网络通常比 raw.githubusercontent.com 更容易访问）
    ("https://api.github.com/repos/bkerler/Loaders/contents/cyanogen/"
     "007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin?ref=main", {"Accept": "application/vnd.github.raw"}),
    ("https://raw.githubusercontent.com/bkerler/Loaders/main/"
     "cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin", {}),
    ("https://github.com/bkerler/Loaders/raw/main/"
     "cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin", {}),
]
EDL_REPO = "https://github.com/bkerler/edl.git"
HERE = Path(__file__).resolve().parent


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
        say("==> sha256sums.txt 中没有匹配当前镜像的条目，跳过校验")
    return ok, checked


def patch_edl(edl_dir):
    """修正 bkerler/edl 在 Windows 上的两个已知小问题（仅在发现问题时修改）。"""
    # 1) 仓库里 edlclient/edl.py 是指向 ../edl.py 的符号链接，Windows 无符号链接权限时
    #    git 会检出为纯文本文件，导致 import 失败 → 用 edl.py 的内容覆盖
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
    # 2) seriallib.py 在导入 ModuleType 之前就把它用在类型注解里，Python 3.10+ 会 NameError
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
    if w and args.loader:
        return [w], None

    if args.no_install:
        die("未找到 edl 工具（--no-install 已禁止自动安装）。\n"
            "请先执行: git clone https://github.com/bkerler/edl && pip install -r edl/requirements.txt\n"
            "然后用 --edl 指定其目录，例如: --edl ./edl")

    # 自动克隆到当前目录 ./edl 并安装依赖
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
    """bkerler/edl 的 Loaders 是 319MB 的 git 子模块，这里只下载需要的那一个 loader 文件。"""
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
    # 自动下载（edl 源码目录里没有 Loaders 子模块，或使用的是 pip 安装的 edl 命令）
    base = edl_dir if edl_dir is not None else Path.cwd()
    dst = base / DEFAULT_LOADER_REL
    if download_loader(dst):
        return dst
    die("找不到 firehose loader，自动下载也失败了。\n"
        "请手动下载后通过 --loader 指定（任意路径均可）:\n"
        f"  https://github.com/bkerler/Loaders/blob/main/cyanogen/{Path(DEFAULT_LOADER_REL).name}\n"
        "例如: python flash.py --loader /path/to/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Openstick UFI003 (MSM8916) Debian 13.8 一键刷写脚本（EDL/9008）",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir", nargs="?", default=None, help="镜像目录（默认：脚本所在目录，其次当前目录）")
    ap.add_argument("--edl", help="edl.py 路径 / edl 所在目录 / edl 命令")
    ap.add_argument("--loader", help="firehose loader 文件")
    ap.add_argument("-y", "--yes", action="store_true", help="不询问，直接刷写")
    ap.add_argument("--force", action="store_true", help="sha256 校验不通过也继续")
    ap.add_argument("--no-install", action="store_true", help="缺少 edl 时不自动克隆/安装")
    ap.add_argument("--dry-run", action="store_true", help="只检查环境与文件，不刷写")
    args = ap.parse_args(argv)

    # 定位镜像目录
    if args.dir:
        img_dir = Path(args.dir).expanduser().resolve()
    elif (HERE / "rootfs.img").exists() or (HERE / "rootfs.bin").exists() \
            or (HERE / "rootfs.img.gz").exists() or (HERE / "rootfs.bin.gz").exists():
        img_dir = HERE
    else:
        img_dir = Path.cwd()
    if not img_dir.is_dir():
        die(f"镜像目录不存在: {img_dir}")

    say(f"镜像目录: {img_dir}")

    # 查找镜像文件
    aboot = img_dir / "aboot.mbn"
    if not aboot.is_file():
        die(f"缺少文件: {aboot}")
    boot, boot_kind = find_image(img_dir, "boot")
    rootfs, rootfs_kind = find_image(img_dir, "rootfs")
    missing = []
    if boot is None:
        missing.append("boot.img / boot.bin（或 .gz）")
    if rootfs is None:
        missing.append("rootfs.img / rootfs.bin（或 .gz）")
    if missing:
        die("缺少镜像文件: " + "、".join(missing) + f"\n请确认目录 {img_dir} 是解压后的完整包。")

    say(f"  aboot  : {aboot.name} ({human(aboot.stat().st_size)})")
    say(f"  boot   : {boot.name} ({human(boot.stat().st_size)}, {boot_kind})")
    say(f"  rootfs : {rootfs.name} ({human(rootfs.stat().st_size)}, {rootfs_kind})")

    # 校验 sha256
    ok, checked = verify_sums(img_dir, [aboot, boot, rootfs])
    if checked and not ok:
        if args.force:
            say("[警告] sha256 校验不通过，--force 已指定，继续。")
        else:
            die("sha256 校验不通过，镜像可能损坏或被修改。确认无误可加 --force 跳过校验。")

    # 准备 edl 与 loader
    edl_cmd, edl_dir = ensure_edl(args, img_dir)
    loader = resolve_loader(args, edl_dir)
    say(f"==> edl    : {' '.join(edl_cmd)}")
    say(f"==> loader : {loader}")

    if args.dry_run:
        say("\n[dry-run] 检查通过，未连接设备、未刷写。去掉 --dry-run 即可开始刷机。")
        return 0

    # 确认
    say("\n即将刷写（请确认设备已进入 9008 / EDL 模式）：")
    say("  1) aboot  <- aboot.mbn      (lk2nd 引导)")
    say(f"  2) boot   <- {boot.name}")
    say(f"  3) rootfs <- {rootfs.name}   (将覆盖设备原有系统)")
    say("  4) reset  （重启进入新系统）")
    if not args.yes:
        try:
            ans = input("\n输入 y 回车继续，其他任意键取消: ").strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes"):
            say("已取消。")
            return 1

    LDR = f"--loader={loader}"

    # 1. 读取分区表并确认设备在线
    say("\n==> [1/5] 读取分区表（检查 9008 连接）...")
    r = subprocess.run(edl_cmd + ["printgpt", LDR], capture_output=True, text=True, errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    say(out.rstrip())
    low = out.lower()
    if r.returncode != 0 or "rootfs" not in low or "aboot" not in low:
        die("未检测到可用的 9008(EDL) 设备，或分区表读取失败。\n"
            "请检查:\n"
            "  1) 设备是否已进入 9008 模式：断电后按住按键插入 USB，Windows 设备管理器应出现\n"
            "     \"Qualcomm HS-USB QDLoader 9008\"\n"
            "  2) Windows 驱动是否为 WinUSB：用 Zadig 选中 05C6:9008，把驱动换成 WinUSB\n"
            "     （不要用 qcusbser 串口驱动，端口号形式 COMx 是不行的）\n"
            "  3) USB 线/接口是否正常，可重新插拔后再试\n"
            "  4) 若设备已在 9008，可查看上方 edl 输出中的具体报错。", code=2)
    try:
        (Path.cwd() / "gpt_before.txt").write_text(out, encoding="utf-8", errors="replace")
        say("    分区表已保存到 gpt_before.txt")
    except OSError:
        pass

    # 2-4. 写入各分区
    steps = [("aboot", aboot, "lk2nd 引导"), ("boot", boot, "启动分区"), ("rootfs", rootfs, "根文件系统（约 400MB~1.5GB，耗时几分钟）")]
    for i, (part, path, desc) in enumerate(steps, start=2):
        say(f"\n==> [{i}/5] 写入 {part} <- {path.name}  ({desc}) ...")
        rc = subprocess.run(edl_cmd + ["w", part, str(path), LDR]).returncode
        if rc != 0:
            die(f"写入 {part} 失败（edl 返回 {rc}）。设备仍处于 9008 模式，可重新插拔后重试。")

    # 5. 重启
    say("\n==> [5/5] 重启设备 ...")
    subprocess.run(edl_cmd + ["reset", LDR])

    say("\n==================================================")
    say("刷写完成！等待约 1 分钟设备启动：")
    say("  - PC 出现新 USB 网卡（RNDIS），设备地址 192.168.5.1")
    say("  - SSH: ssh user@192.168.5.1  密码 1（首次登录后请 passwd 修改）")
    say("  - 检查扩容: df -h /  应看到约 3.3G")
    say("  - 开热点:   sudo bash /usr/local/sbin/openstick-hotspot.sh")
    say("==================================================")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已中断。")
        sys.exit(130)
