"""Install CaiBiTV into the project-local Windows environment only."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv"
PYTHON = ENV / "Scripts" / "python.exe"
RUN = [str(PYTHON), "-I", "-B", "-X", "utf8"]


def prepare():
    print("[1/3] 检查本地 Python 环境…", flush=True)
    for item in ("requirements.txt", "serve.py", "web/index.html", "caibitv/studio.py"):
        if not (ROOT / item).is_file():
            raise RuntimeError(f"缺少 {item}，请先将完整项目解压到可写目录。")
    if ENV.is_symlink() or ENV.is_junction():
        raise RuntimeError(".venv 指向其他目录，为保护已有环境，已停止。请使用独立的项目目录。")
    if not ENV.exists() or (ENV.is_dir() and not any(ENV.iterdir())):
        venv.EnvBuilder(with_pip=True).create(ENV)
    if not all(p.is_file() for p in (ENV / "pyvenv.cfg", PYTHON, PYTHON.with_name("pythonw.exe"))):
        raise RuntimeError("现有 .venv 不是完整的 Windows 虚拟环境。请先将其改名保留，再运行 setup.cmd。")
    # Check the actual interpreter inside .venv before invoking pip there.
    return subprocess.call([*RUN, str(Path(__file__).resolve()), "--inside"], cwd=ROOT)


def install():
    if sys.prefix == sys.base_prefix or not ENV.samefile(sys.prefix):
        raise RuntimeError("未进入当前项目的 .venv，已停止以免修改其他 Python 环境。")
    print("[2/3] 安装项目依赖。首次运行需要联网，请稍候…", flush=True)
    env = os.environ.copy()
    # Do not let external pip installation destinations redirect writes.
    for key in ("PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER", "PIP_PYTHON"):
        env.pop(key, None)
    env["PIP_CONFIG_FILE"] = os.devnull
    if importlib.util.find_spec("pip") is None:
        subprocess.run([*RUN, "-m", "ensurepip"], check=True, env=env)
    pip = [*RUN, "-m", "pip", "--require-virtualenv", "--disable-pip-version-check", "--no-input"]
    subprocess.run([*pip, "install", "--only-binary=:all:", "-r", str(ROOT / "requirements.txt")],
                   check=True, env=env)
    print("[3/3] 验证依赖和网页版入口…", flush=True)
    subprocess.run([*pip, "check"], check=True, env=env)
    import numpy
    import pandas
    import pyarrow
    import imageio_ffmpeg
    from demoparser2 import DemoParser
    from PIL import Image
    sys.path.insert(0, str(ROOT))
    from caibitv.studio import StudioApp
    from caibitv.local_http import make_server
    print("配置完成。请双击「启动网页版.cmd」打开本地剪辑台。")
    print("录制比赛另需 Steam、CS2 和 CS Demo Manager。本脚本不会安装或启动它们。")
    return 0


if __name__ == "__main__":
    try:
        if os.name != "nt" or sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
            raise RuntimeError("需要 Windows 64 位 Python 3.12。已有环境不匹配时，请先将 .venv 改名保留。")
        raise SystemExit(install() if sys.argv[1:] == ["--inside"] else prepare())
    except subprocess.CalledProcessError as exc:
        print("安装或依赖检查未通过，请根据上方提示检查网络与 Python 环境，再运行 setup.cmd。", file=sys.stderr)
        raise SystemExit(exc.returncode)
    except (OSError, RuntimeError, ImportError, ValueError) as exc:
        print(f"配置未完成。{exc}", file=sys.stderr)
        raise SystemExit(1)
