from pathlib import Path
import hashlib
import os
import re
import shutil
import zipfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
OUTPUT = ROOT / "output"
MUSIC = ROOT / "music"
AUDIO = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".opus"}
VIDEO = {".mp4", ".mov", ".webm", ".avi", ".mkv", ".m4v"}
IMAGES = {".jpg", ".jpeg", ".webp", ".png", ".bmp"}
DEMOS = {".zip", ".dem"}

def ensure_dirs():
    for folder in (WORK, OUTPUT, MUSIC):
        folder.mkdir(exist_ok=True)

def local(name, suffixes=None, is_dir=False):
    value = str(name or "").strip().strip('"')
    if not value or value.startswith(("//", "\\\\")):
        raise ValueError("请选择本地文件或文件夹。")
    path = Path(value).expanduser().resolve()
    if is_dir:
        if not path.is_dir():
            raise ValueError(f"找不到目录 {path}")
    elif not path.is_file() or (suffixes and path.suffix.lower() not in suffixes):
        raise ValueError(f"文件不存在或类型不匹配 · {path.name}")
    return path

def key(path):
    st = path.stat()
    return hashlib.sha256(f"{path}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]

def newest(dirs, extensions):
    items = [p for path in dirs if path.is_dir() for p in path.iterdir()
             if p.is_file() and p.suffix.lower() in extensions]
    return sorted(items, key=lambda p: p.stat().st_mtime_ns, reverse=True)

def recent():
    return newest([Path(os.getenv("APPDATA", str(WORK))) / "5E对战平台" / "demo",
                   Path(os.getenv("CAIBITV_DEMO_DIR") or "E:/5EDemocache"),
                   ROOT / "demos"], DEMOS)

def get_demo(source):
    source = local(source, DEMOS)
    if source.suffix.lower() == ".dem":
        result = source
    else:
        folder = WORK / key(source)
        folder.mkdir(exist_ok=True, parents=True)
        result = folder / "match.dem"
        if not result.exists():
            with zipfile.ZipFile(source) as z:
                members = [m for m in z.infolist() if m.filename.lower().endswith(".dem") and not m.is_dir()]
                if len(members) != 1:
                    raise ValueError("压缩包需要恰好一份 .dem。多场比赛请先解压并选择其中一场。")
                info = members[0]
                if not 16 <= info.file_size <= 4 * 1024**3:
                    raise ValueError("Demo 体积异常，请检查文件。")
                if shutil.disk_usage(folder).free < info.file_size + 100 * 1024**2:
                    raise ValueError("解压空间不足。")
                with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
                    temp = Path(f.name)
                    try:
                        with z.open(info) as stream:
                            shutil.copyfileobj(stream, f, length=1024*1024)
                        f.close()
                        temp.replace(result)
                    finally:
                        f.close()
                        temp.unlink(missing_ok=True)
    with result.open("rb") as inp:
        if inp.read(8) != b"PBDEMS2\x00":
            raise ValueError("不支持此文件。请使用 CS2 的原始比赛 Demo。")
    return result

def slug(s):
    return re.sub(r"[^\w.-]+", "-", str(s))[:36].strip(" .-") or "player"

def natural(p):
    return [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)", p.name)]
