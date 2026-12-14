"""Frame-accurate beat grid, hard cuts and a continuous soundtrack for the POV reel."""
from __future__ import annotations
import os
import math
import subprocess
import re
import json
import time
import uuid
import tempfile
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
from PIL import Image
from .inputs import OUTPUT, WORK, slug, natural, VIDEO
from .card import slate
from .swing import render as swing

FF = imageio_ffmpeg.get_ffmpeg_exe()
FPS=30
NO_WINDOW=getattr(subprocess, "CREATE_NO_WINDOW", 0)
EXPORT_SIZES = {720: (1280, 720), 1080: (1920, 1080), 1440: (2560, 1440)}


@lru_cache(maxsize=256)
def _probe(path, mtime_ns, size):
    # Duration, audio and pixel dimensions come from the same metadata read.
    # mtime and file size invalidate this entry after replacing a cached take.
    p=subprocess.run([FF,'-nostdin','-hide_banner','-i',str(path)],stdin=subprocess.DEVNULL,
                     capture_output=True,creationflags=NO_WINDOW,timeout=45)
    s=p.stderr.decode('utf-8','replace')
    t=re.search(r'Duration: (\d+):(\d+):([\d.]+)',s)
    dims=re.search(r'^\s*Stream #.*?Video: .*?,\s*(\d+)x(\d+)\b', s, re.MULTILINE)
    if not t or not dims:
        raise ValueError(f'无法读取视频 {Path(path).name}，请先检查文件能否播放。')
    duration=int(t[1])*3600+int(t[2])*60+float(t[3])
    return duration, 'Audio: ' in s, (int(dims[1]), int(dims[2]))


def _metadata(path):
    path=Path(path).resolve()
    try:
        stat=path.stat()
    except OSError as exc:
        raise ValueError(f'无法读取视频 {path.name}。') from exc
    return _probe(path, stat.st_mtime_ns, stat.st_size)


def media(path):
    return _metadata(path)[:2]


def dimensions(path) -> tuple[int, int]:
    """Return the encoded video width and height, prior to scaling."""
    return _metadata(path)[2]

def timeline(deaths, bpm=126, beats=10):
    if not math.isfinite(bpm) or not 80<=bpm<=195 or beats not in (8,10,12):
        raise ValueError('配乐速度范围 80–195 BPM，镜头长度选择 8、10 或 12 拍。')
    # Quantize absolute boundaries, not lengths. 18 deaths at 126 BPM => 89.53 seconds.
    def frame(b): return round(b*60*FPS/bpm)
    plan=[]
    b=8
    for d in deaths:
        plan.append(dict(round=d['round'],tick=d['tick'],start=frame(b),hit=frame(b+beats-1),end=frame(b+beats)))
        b+=beats
    if not plan:
        raise ValueError('所选玩家没有阵亡事件。')
    return plan

def from_folder(folder,count,tail):
    files=sorted([x for x in folder.iterdir() if x.suffix.lower() in VIDEO and x.is_file()],key=natural)
    if len(files)!=count:
        raise ValueError(f"目录内找到 {len(files)} 段，需要 {count} 段。请按阵亡顺序每次单独录一段，用数字命名。")
    result=[]
    for p in files:
        duration=media(p)[0]
        if not 0<tail<duration:
            raise ValueError(f"请校正 {p.name} 的阵亡后余量。")
        result.append((p,duration-tail))
    return result

def output_stem(player):
    return OUTPUT / f"彩笔TV-{slug(player['name'])}-{player['k']}K{player['d']}D-{time.strftime('%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"

def make(match, player, takes, progress, music=None, photo=None, bpm=126.0,
         beats=10, music_start=0., game=0.34, shift=0., intro=None, *, height=720):
    if not isinstance(height, int) or height not in EXPORT_SIZES:
        raise ValueError('导出高度请选择 720、1080 或 1440。')
    resolution=EXPORT_SIZES[height]
    canvas=f'{resolution[0]}:{resolution[1]}'
    plan=timeline(player['deaths'],bpm,beats)
    if not (0<=game<=1 and -1<=shift<=1 and 0<=music_start<=3600):
        raise ValueError('请检查音量、配乐和画面时差。')
    if len(takes)!=len(plan):
        raise ValueError(f"回放有 {len(plan)} 次阵亡，实际片段数 {len(takes)} 不一致。")
    length=plan[-1]['end']/FPS
    base=output_stem(player)
    output=Path(str(base)+".mp4")
    cover=Path(str(base)+".png")
    if intro:
        with Image.open(intro) as src:
            src.convert("RGB").save(cover)
    else:
        slate(match,player,photo,still=takes[0][0]).save(cover)
    progress('正在编排战绩片头和每次阵亡的切点')
    with tempfile.TemporaryDirectory(prefix='edit-',dir=WORK) as td:
        folder=Path(td)
        if not music:
            music=folder/'原创电摇.wav'
            music_start=0
            swing(music,length+1,bpm)
        temp=folder/'video.mp4'
        opening=plan[0]['start']
        args=[FF,'-nostdin','-hide_banner','-loglevel','error','-filter_complex_threads','3',
              '-loop','1','-framerate',str(FPS),'-t',str((opening+2)/FPS),'-i',str(cover)]
        fmt=(f'scale={canvas}:force_original_aspect_ratio=decrease:force_divisible_by=2:'
             f'flags=lanczos+accurate_rnd,pad={canvas}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p')
        afmt='aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo'
        filters=[f'[0:v]{fmt},trim=end_frame={opening},setpts=PTS-STARTPTS[v0]',
                 f'anullsrc=r=48000:cl=stereo,atrim=end_sample={opening*1600},{afmt}[a0]']
        for i,((video,death),event) in enumerate(zip(takes,plan,strict=True),1):
            duration,audio,source_size=_metadata(video)
            death+=shift
            if death<.1 or death>duration+.15:
                raise ValueError(f'第 {i} 段未覆盖阵亡点，视频长 {duration:.2f} 秒，需至 {death:.2f} 秒。')
            frames=event['end']-event['start']
            need=(event['hit']-event['start'])/FPS
            start=max(0,death-need)
            pad=max(0,round((need-death)*FPS))
            if pad>2*FPS:
                raise ValueError(f'第 {i} 段前摇过短。请减少每段拍数或更换更长的录像。')
            args+=['-threads','1','-ss',f'{start:.6f}','-t',f'{frames/FPS+.12:.6f}','-i',str(video)]
            filters.append(f'[{i}:v:0]setpts=PTS-STARTPTS,fps={FPS},{fmt},tpad=start={pad}:start_mode=clone:stop_mode=clone:stop={frames},trim=end_frame={frames},setpts=PTS-STARTPTS[v{i}]')
            sound=f'[{i}:a:0]asetpts=PTS-STARTPTS,{afmt},adelay={pad*1600}S:all=1,apad' if audio else f'anullsrc=r=48000:cl=stereo,{afmt}'
            filters.append(sound+f',atrim=end_sample={frames*1600},asetpts=PTS-STARTPTS,afade=in:d=0.015,afade=out:st={frames/FPS-.04:.6f}:d=0.04[a{i}]')
            event.update(source=Path(video).name,source_resolution=source_size,
                         source_start=round(start,4),death_seconds=round(death,4),pad_frames=pad)
        args+=['-stream_loop','-1','-ss',str(music_start),'-t',str(length+.5),'-i',str(music)]
        labels=''.join(f'[v{i}][a{i}]' for i in range(len(takes)+1))
        filters += [
            f'{labels}concat=n={len(takes)+1}:v=1:a=1[vc][ac]',
            f'[vc]fps={FPS},fade=t=out:st={length-.29:.6f}:d=0.26[vout]',
            f'[ac]volume={game}[fx]',
            f'[{len(takes)+1}:a:0]asetpts=PTS-STARTPTS,{afmt},volume=0.85[bg]',
            f'[fx][bg]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.955:latency=1,afade=out:st={length-.75:.6f}:d=0.72[aout]']
        desc=folder/'filters.txt'
        desc.write_text(';\n'.join(filters),encoding='utf-8')
        args+=['-/filter_complex',str(desc),'-map','[vout]','-map','[aout]','-t',f'{length:.7f}',
               '-c:v','libx264','-threads','6','-preset','veryfast','-crf','17','-pix_fmt','yuv420p',
               '-c:a','aac','-b:a','192k','-movflags','+faststart','-progress','pipe:1',str(temp)]
        with (folder/'errors.log').open('wb') as err, subprocess.Popen(
                args,stdout=subprocess.PIPE,stderr=err,stdin=subprocess.DEVNULL,creationflags=NO_WINDOW) as proc:
            for row in proc.stdout:
                if row.startswith(b'out_time_us=') and row[12:].strip().isdigit():
                    progress(f"合成画面与音乐 · {min(99,int(int(row[12:])/(length*10000)))}%")
            code=proc.wait()
        if code or not temp.exists():
            msg=(folder/'errors.log').read_text('utf8',errors='replace')[-680:]
            raise RuntimeError('合成失败，请检查音轨或视频。'+msg)
        duration,has_audio,actual_size=_metadata(temp)
        if actual_size != resolution:
            raise RuntimeError('成片分辨率与设置不符。')
        if abs(duration-length)>.15 or not has_audio:
            raise RuntimeError('成片缺少音频或时长不符，请检查片段。')
        temp.replace(output)
    output.with_suffix('.json').write_text(json.dumps(dict(player=player['name'],map=match['map'],bpm=bpm,
        bgm=Path(music).name,music_start=music_start,beats=beats,game_volume=game,frame_rate=FPS,
        resolution=actual_size,source_resolutions=list(dict.fromkeys(e['source_resolution'] for e in plan)),
        duration=duration,timeline=plan),ensure_ascii=False,indent=2),encoding='utf8')
    return output
