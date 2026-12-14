"""Local render orchestration and reusable, per-match POV caches."""
from pathlib import Path
import json
import os
from .inputs import local, DEMOS, AUDIO, IMAGES, WORK, get_demo, key, ensure_dirs
from .analysis import analyze
from .portraits import portrait
from .scoreboard import restore
from .edit import EXPORT_SIZES, from_folder, timeline, make
from .recorder import record

def load(source):
    ensure_dirs()
    path=local(source,DEMOS)
    demo=get_demo(path)
    workspace=WORK/key(path)
    workspace.mkdir(parents=True,exist_ok=True)
    cache=workspace/'analysis.json'
    if cache.is_file() and cache.stat().st_mtime >= Path(__file__).with_name("analysis.py").stat().st_mtime:
        data=json.loads(cache.read_text("utf8"))
    else:
        data=analyze(demo)
        cache.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    # Manually transcribed 5E scoreboard, scoped to this exact input. Keep event data intact.
    board = workspace / 'five.json'
    if not restore(data,workspace) and board.is_file():
        rows = json.loads(board.read_text('utf-8-sig'))
        names = [p['name'] for p in players(data)]
        if (len(set(names)) != len(names) or set(rows) != set(names)
            or any(not isinstance(row,list) or len(row)!=11 or
                   not all(isinstance(n,(int,float)) for n in row) for row in rows.values())):
            raise ValueError('请检查这场比赛手填的 five.json，需包含每位选手的 11 项数据。')
        data['five'] = rows
        data['five_image'] = str(board.with_suffix('.png'))
    return data,demo,workspace

def players(data):
    return [p for t in data['teams'] for p in t['players']]

def cached(work,player):
    index=work/player['id']/'takes.json'
    if not index.is_file():
        return []
    try:
        takes=[(Path(p),float(t)) for p,t in json.loads(index.read_text('utf8'))]
        if len(takes)==len(player['deaths']) and all(
                p.resolve().is_relative_to(index.parent.resolve()) and p.is_file() and p.stat().st_size
                for p,_ in takes):
            return takes
    except (OSError,TypeError,ValueError):
        pass
    return []

def produce(project,player,progress=print,*,folder=None,tail=1.5,refresh=False,allow_record=True,height=720,**kwargs):
    data,demo,work=project
    if type(height) is not int or height not in EXPORT_SIZES:
        raise ValueError('请选择 720p、1080p 或 1440p。')
    timeline(player["deaths"],kwargs.get('bpm',126),kwargs.get('beats',10))
    if kwargs.get("music"): kwargs['music']=local(kwargs['music'], AUDIO)
    if 'photo' not in kwargs or kwargs['photo'] is None:
        kwargs['photo'] = portrait(player)
    if kwargs.get("photo"): kwargs['photo']=local(kwargs['photo'], IMAGES)
    if kwargs.pop('auto_avatar', False):
        kwargs['photo']=None
    if kwargs.get("intro"): kwargs['intro']=local(kwargs['intro'], IMAGES)
    if folder:
        progress("正在读取已录片段")
        takes=from_folder(local(folder,is_dir=True),len(player["deaths"]),tail)
    else:
        takes=[] if refresh else cached(work,player)
        if not takes:
            if allow_record is not True:
                raise ValueError('录制缓存已变化，请刷新页面并确认是否启动 CS2。')
            dest=work/player["id"]
            takes=record(demo,player,data['tickrate'],dest,progress,height=height)
            if len(takes)!=len(player["deaths"]):
                raise ValueError('本次录制片段不完整，已保留原缓存。')
            tmp=dest/'takes.tmp'
            tmp.write_text(json.dumps([[str(p),offset] for p,offset in takes]),encoding='utf8')
            tmp.replace(dest/"takes.json")
        else:
            progress("复用上次录制的第一视角")
    return make(data,player,takes,progress,height=height,**kwargs)
