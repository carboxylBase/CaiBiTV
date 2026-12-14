"""Offline POV capture via CS Demo Manager 3.21 CLI.

See https://cs-demo-manager.com/docs/cli#generate-videos . Explicit sequences
avoid player mode combining near events, so each death keeps a known offset.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Callable


_ROOT = Path(__file__).resolve().parents[1]
_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_WIDTHS = {720: 1280, 1080: 1920, 1440: 2560}
_FPS = 30
_CLI_NAMES = ("csdm.cmd", "cs-demo-manager.exe", "csdm.exe", "csdm")
_MISSING = "未找到 CS Demo Manager。请安装 3.21.1 或更新版，或指定完整安装目录里的 csdm.cmd。"


def _locate(path: Path) -> Path | None:
    if path.is_dir():
        return next((p for name in _CLI_NAMES if (p := _locate(path / name))), None)
    if not path.is_file() or path.name.lower() not in _CLI_NAMES:
        return None
    if path.name.lower() in {"csdm.cmd", "cs-demo-manager.exe"}:
        if not (path.parent / "cs-demo-manager.exe").is_file():
            return None
        if not (path.parent / "resources" / "app.asar").is_file():
            return None
    return path.resolve()


def find_csdm() -> str:
    """Return an installed/portable CLI path, or an empty string."""
    roots = [
        _ROOT / "tools" / "csdm",
        _ROOT.with_name(_ROOT.name + "-lab") / "csdm",
    ]
    paths = [Path(value) for name in ("CAIBITV_CSDM", "CSDM_PATH")
             if (value := os.getenv(name))]
    for root in roots:
        paths.extend((root, root / "win-unpacked", root / "CS Demo Manager"))
    paths.extend(Path(p) for name in ("csdm.cmd", "csdm", "cs-demo-manager.exe")
                 if (p := shutil.which(name)))
    for key in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        if base := os.getenv(key):
            for name in ("CS Demo Manager", "cs-demo-manager"):
                paths.append(Path(base) / ("Programs" if key == "LOCALAPPDATA" else "") / name)
    return next((str(found) for path in paths if (found := _locate(path))), "")


def _portable_home(path: Path) -> Path | None:
    for folder in (path.parent, path.parent.parent):
        if folder.name.lower() == "csdm" and folder.parent.name.lower() == "caibitv-lab":
            return folder.parent / "csdm-home"
    return None


def _command(path: Path) -> tuple[list[str], dict[str, str]]:
    """Mirror upstream build-assets/bin/csdm.cmd without invoking cmd.exe."""
    env = os.environ.copy()
    home = _portable_home(path)
    if home:
        # The Windows build stores .csdm (logs, settings and database) under
        # os.homedir(). Its CLI daemon inherits these child-only variables.
        (home / "temp").mkdir(parents=True, exist_ok=True)
        env.update(USERPROFILE=str(home), HOME=str(home),
                   TEMP=str(home / "temp"), TMP=str(home / "temp"))
    if path.name.lower() in {"csdm.cmd", "cs-demo-manager.exe"}:
        env["ELECTRON_RUN_AS_NODE"] = "1"
        return [str(path.parent / "cs-demo-manager.exe"),
                str(path.parent / "resources" / "app.asar" / "cli.js")], env
    return [str(path)], env


def _game_root(home: Path | None = None) -> Path:
    import winreg

    settings = (home or Path.home()) / ".csdm" / "settings.json"
    if settings.is_file():
        try:
            cfg = json.loads(settings.read_text(encoding="utf-8-sig")).get("playback", {})
            if cfg.get("customCs2LocationEnabled") and cfg.get("cs2ExecutablePath"):
                exe = Path(cfg["cs2ExecutablePath"])
                if exe.is_file():
                    return exe.resolve().parents[3]
        except (ValueError, OSError, AttributeError, IndexError) as exc:
            raise RuntimeError("无法读取 CS Demo Manager 的 CS2 路径设置，请检查其回放设置。") from exc

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
        text = (steam / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8-sig")
        for folder in re.findall(r'"path"\s*"([^"]+)"', text):
            game = Path(folder.replace("\\\\", "\\")) / "steamapps/common/Counter-Strike Global Offensive"
            if (game / "game/bin/win64/cs2.exe").is_file():
                return game
    except OSError as exc:
        raise RuntimeError("未能读取 Steam 游戏库。请先打开 Steam 并确认 CS2 已安装。") from exc
    raise RuntimeError("未能定位 CS2。请在 CS Demo Manager 的回放设置中选择正确的 CS2 路径。")


def _required_gib(config: dict, tickrate: float) -> int:
    """Conservative budget for raw frames in the game folder before encoding."""
    seconds = sum((s["endTick"] - s["startTick"]) / tickrate for s in config["sequences"])
    bytes_per_sec = config["width"] * config["height"] * 4 * config["framerate"]
    return math.ceil(seconds * bytes_per_sec / 2**30) + 2


def _preflight(config: dict, tickrate: float, cli: Path) -> None:
    if os.name != "nt":
        return
    game = _game_root(_portable_home(cli))
    # CS:DM removes its work directories before recording. Never risk a
    # previous session's raw footage or a nonempty folder owned by the user.
    for name in ("movie", "csdm"):
        folder = game / "game/csgo" / name
        if folder.is_symlink() or folder.is_junction() or (folder.exists() and any(folder.iterdir())):
            raise RuntimeError(f"请先备份并移走旧录制工作目录，避免 CS:DM 覆盖其中的数据：{folder}")
    required = _required_gib(config, tickrate)
    free = shutil.disk_usage(game).free / 2**30
    if free < required:
        hint = "可先降低录制分辨率或释放空间。" if config["height"] > 720 else "请先释放空间。"
        raise RuntimeError(f"CS2 所在的 {game.drive} 盘空间不足，剩余 {free:.1f} GiB。"
                           f"{config['height']}p 录制需临时预留约 {required} GiB。{hint}")
    try:
        tasklist = Path(os.environ["SystemRoot"]) / "System32" / "tasklist.exe"
        processes = subprocess.check_output(
            [str(tasklist), "/FO", "CSV", "/NH"], timeout=15, creationflags=_HIDDEN,
        ).lower()
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("无法确认 Steam 和 CS2 是否在运行，请稍后重试。") from exc
    if b'"cs2.exe"' in processes or b'"csgo.exe"' in processes:
        raise RuntimeError("请先退出正在运行的 CS2 或 CS:GO，再开始自动录制。")
    if b'"steam.exe"' not in processes:
        raise RuntimeError("请先打开并登录 Steam，保持 CS2 关闭，再开始自动录制。")


def _plan(demo: Path, player: dict, rate: float, output: Path,
          *, height: int = 720) -> tuple[dict, list[float]]:
    if type(height) is not int or height not in _WIDTHS:
        raise ValueError("录制分辨率仅支持 720p、1080p 或 1440p。")
    sid = str(player.get("id", ""))
    if not re.fullmatch(r"[1-9][0-9]{16}", sid):
        raise ValueError("无法锁定视角，请选择有 SteamID64 的真实玩家。")
    if not player.get("deaths"):
        raise ValueError("该玩家没有死亡记录。")
    if not math.isfinite(rate) or not 1 <= rate <= 1024:
        raise ValueError("Demo tickrate 无效。")
    offsets, sequences = [], []
    for n, event in enumerate(player["deaths"], 1):
        tick = int(event["tick"])
        start = max(1, int(event["start_tick"]), tick - round(6 * rate))
        end = min(int(event["end_tick"]), tick + round(1.5 * rate))
        if not start < tick < end:
            raise ValueError(f"第 {n} 个死亡点超出该回合的有效时间范围。")
        offsets.append((tick - start) / rate)
        sequences.append({
            "number": n, "startTick": start, "endTick": end,
            "playerCameras": [{"tick": start, "playerSteamId": sid, "playerName": sid}],
            "playersOptions": [], "cameras": [],
            "showOnlyDeathNotices": False, "showXRay": False, "showAssists": True,
            "deathNoticesDuration": 5, "recordAudio": True, "playerVoicesEnabled": False,
        })
    return {
        "demoPath": str(demo), "outputFolderPath": str(output),
        "recordingSystem": "CS", "recordingOutput": "video", "encoderSoftware": "FFmpeg",
        "width": _WIDTHS[height], "height": height, "framerate": _FPS,
        "closeGameAfterRecording": True, "concatenateSequences": False,
        "trueView": False, "sequences": sequences,
        "ffmpegSettings": {
            "audioBitrate": 192, "constantRateFactor": 18,
            "customLocationEnabled": False, "customExecutableLocation": "",
            "videoContainer": "mp4", "videoCodec": "libx264", "audioCodec": "aac",
            "inputParameters": "", "outputParameters": "",
        },
    }, offsets


def _run(cli: Path, args: list[str], log: Path, label: str, progress: Callable[[str], None],
         timeout: int) -> str:
    prefix, env = _command(cli)
    progress(label)
    start = time.monotonic()
    # In JSON mode CS:DM routes diagnostics to stderr. Its stdout must remain
    # machine-readable even during first-run setup and progress reporting.
    output = log.with_suffix(".json") if "--json" in args else log
    with log.open("xb") as stream, (output.open("xb") if output != log else nullcontext(stream)) as stdout:
        try:
            process = subprocess.Popen(
                [*prefix, *args], env=env, stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stream, shell=False, creationflags=_HIDDEN,
            )
        except OSError as exc:
            raise RuntimeError(f"CS Demo Manager 启动失败，请检查安装目录。{exc}") from exc
        while True:
            try:
                code = process.wait(timeout=5)
                break
            except subprocess.TimeoutExpired:
                elapsed = int(time.monotonic() - start)
                if elapsed >= timeout:
                    # Only the CLI client belongs to us. Do not kill a shared
                    # CS:DM daemon, Steam or a game started by another process.
                    process.kill()
                    process.wait()
                    raise RuntimeError(f"{label}超时。请在 CS:DM 中检查后台队列后再试。日志：{log}")
                stage=label
                if log.name == "record.log":
                    try:
                        tail=log.read_text("utf-8",errors="ignore")[-1600:]
                        encoded=re.findall(r"Converting sequence [^\r\n]*?\((\d+/\d+)\)",tail)
                        if encoded:
                            stage=f"片段编码 {encoded[-1]}  ·  已退出游戏"
                        elif "Installing FFmpeg" in tail and "Recording " not in tail:
                            stage="首次准备 FFmpeg"
                        else:
                            movie=_game_root(_portable_home(cli)) / "game/csgo/csdm/movie"
                            n=sum(p.is_dir() for p in movie.iterdir()) if movie.is_dir() else 0
                            if n: stage=f"正在录制第 {n} 段"
                    except (OSError,RuntimeError):
                        pass
                progress(f"{stage}  ·  已用时 {elapsed // 60} 分 {elapsed % 60} 秒")
    if code:
        text = log.read_text(encoding="utf-8-sig", errors="replace").strip()
        raise RuntimeError(f"{label}失败。请检查 CS:DM、Steam 与回放版本。日志：{log}\n{text[-450:]}")
    return output.read_text(encoding="utf-8-sig", errors="replace").strip()


def _clips(folder: Path, sequences: list[dict], offsets: list[float]) -> list[tuple[Path, float]]:
    # The CLI nests exports under a new UUID folder. Match the actual recorded
    # ticks and sequence index, never mtime or alphabetical order (1, 10, 2).
    result = []
    for seq, seconds in zip(sequences, offsets, strict=True):
        name = f"sequence-{seq['number']}-tick-{seq['startTick']}-to-{seq['endTick']}.mp4"
        matches = list(folder.rglob(name))
        if len(matches) != 1 or not matches[0].stat().st_size:
            raise RuntimeError(f"第 {seq['number']} 段录制缺失、重复或为空，请检查 {folder} 中的录制日志。")
        result.append((matches[0], seconds))
    return result


def record(demo: Path, player: dict, tickrate: float, out_dir: Path,
           progress: Callable[[str], None], csdm: str = "", *,
           height: int = 720) -> list[tuple[Path, float]]:
    """Request native 16:9 captures. Return (MP4 path, death time in seconds) pairs."""
    demo = Path(demo).resolve(strict=True)
    if not demo.is_file() or demo.suffix.lower() != ".dem":
        raise ValueError("请选择解压后的 .dem 文件。")
    cli_path = csdm or find_csdm()
    cli = _locate(Path(cli_path)) if cli_path else None
    if not cli:
        raise RuntimeError(_MISSING)
    root = Path(out_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    session = Path(tempfile.mkdtemp(prefix="pov-", dir=root))
    # CS:DM creates and deletes sidecars next to the demo. Isolate them from
    # the user's .dem.json, .dem.timeline.json and .dem.cameras.json files.
    source = session / "match.dem"
    config, offsets = _plan(source, player, float(tickrate), session, height=height)
    _preflight(config, float(tickrate), cli)
    cfg = session / "capture.json"
    # CS:DM strips JSONC comments before parsing, including '#' inside paths.
    cfg.write_text(json.dumps(config, indent=2).replace("#", r"\u0023").replace("/", r"\/"),
                   encoding="utf-8")
    try:
        os.link(demo, source)
    except OSError:
        shutil.copyfile(demo, source)
    _run(cli, ["analyze", str(source), "--source", "5eplay"], session / "analyze.log",
         "CS:DM 解析比赛", progress, 900)
    state = _run(cli, ["video", "list", "--json", "--quiet"], session / "queue.log",
                 "检查录制队列", progress, 90)
    try:
        queue = json.loads(state)["videos"]
    except (ValueError, TypeError, KeyError) as exc:
        raise RuntimeError(f"无法读取 CS:DM 队列。请检查版本及日志：{session / 'queue.log'}") from exc
    if any(v["status"] not in {"success", "error"} for v in queue):
        raise RuntimeError("CS:DM 队列中有其他任务。请在 CS:DM 中处理完已有任务后再试。")
    _run(cli, ["video", "--config-file", str(cfg)], session / "record.log",
         f"CS2 正在录制 {len(offsets)} 个 {height}p 第一视角片段",
         progress, 1200 + math.ceil(180 * len(offsets) * (height / 720) ** 2))
    return _clips(session, config["sequences"], offsets)
