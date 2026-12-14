"""The loopback web editor is a client of the same Demo, card and export pipeline."""
from pathlib import Path
from io import BytesIO
from datetime import datetime
import hashlib
import json
import os
import re
import subprocess
import threading
import traceback
import uuid
import zipfile

from PIL import Image, ImageOps
from . import workflow as wf
from .inputs import (MUSIC, WORK, OUTPUT, ROOT, AUDIO, ensure_dirs, newest, recent, key)
from .card import slate, icons_for
from .edit import EXPORT_SIZES, dimensions, output_stem, timeline
from .scoreboard import read_sheet, checked, save_sheet, encode_png

TRACK = 'Swingrowers - Butterfly.mp3'


def _maps():
    return {p.stem:p for p in (ROOT/'maps').glob('*.png') if re.fullmatch('[a-z0-9_]+',p.stem)}


def _fingerprint(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def _custom(project,player,source=None):
    # Never carry custom photos from one match to another.
    folder=project[2]/'web-portraits'
    dest=folder/(hashlib.sha256(str(player['id']).encode()).hexdigest()+'.png')
    if source:
        folder.mkdir(exist_ok=True)
        try:
            with Image.open(source) as im:
                if im.width*im.height>24_000_000:
                    raise ValueError('请使用较小的头像图片。')
                im=ImageOps.exif_transpose(im).convert('RGB')
                im.thumbnail((1024,1024),Image.Resampling.LANCZOS)
                temp=dest.with_suffix('.tmp')
                im.save(temp,format='PNG')
                temp.replace(dest)
        except (OSError,Image.DecompressionBombError) as err:
            raise ValueError('无法读取头像，请尝试 PNG 或 JPG。') from err
    return dest if dest.is_file() else None


def _picture(path):
    if path:
        with Image.open(path) as src:
            im=ImageOps.fit(ImageOps.exif_transpose(src).convert('RGB'),(80,80))
            return encode_png(im)
    return ''


class StudioApp:
    def __init__(self):
        ensure_dirs()
        self.lock=threading.RLock()
        self.project=None
        self.version=uuid.uuid4().hex
        self.maps=_maps()
        self.job={'status':'idle'}
        self.files={}
        self.songs={}
        self.outputs={}
        self.draft=None
        self.source=''

    def _choose(self, path, name):
        try:
            project=wf.load(path)
        except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
            raise ValueError('读取比赛失败，请检查 Demo 或压缩包。'+str(exc)[:220]) from exc
        self.project=project
        self.source=name
        self.draft=None
        return self._changed()

    def _changed(self):
        self.version=uuid.uuid4().hex
        return self.state()

    def _require(self, opts):
        if not self.project or opts.get('version')!=self.version:
            raise ValueError('比赛状态已更新，请刷新页面后重试。')

    def _player(self, opts):
        self._require(opts)
        for player in wf.players(self.project[0]):
            if player['id']==opts.get('player'):
                return player
        raise ValueError('请先在双方名单中选择一位主角。')

    def _available(self):
        if self.job['status']=='running':
            raise ValueError('正在录制或合成，请等本次任务完成。')

    def state(self):
        self.files={key(p):p for p in recent()[:12]}
        items=[]
        for ident,p in self.files.items():
            # Even without the optional image pack, 5E filenames identify maps.
            match=re.search(r'(?:^|_)((?:de|cs|ar)_[a-z0-9_]+)$',p.stem.lower())
            map_id=match[1] if match else ''
            items.append(dict(id=ident,name=p.name,map=map_id,art=map_id in self.maps,
                              size=round(p.stat().st_size/1048576,1),
                              date=datetime.fromtimestamp(p.stat().st_mtime).strftime('%m-%d %H:%M')))
        self.songs={key(p):p for p in newest([MUSIC],AUDIO)}
        songs=[dict(id=k,name=p.name,start=.305 if p.name==TRACK else 0) for k,p in self.songs.items()]
        songs.sort(key=lambda s:s['name']!=TRACK)
        state={'version':self.version,'recent':items,'music':songs,'job':self.job,'match':None,
               'backdrop':'de_mirage' if 'de_mirage' in self.maps else next(iter(self.maps),'')}
        if self.project:
            data,_,work=self.project
            icons=icons_for(data)
            board=data.get('board')
            manual=data.get('five',{})
            stats={row['id']:row['stats'] for row in board['rows']} if board else {}
            teams=[]
            for t in data['teams']:
                group=[]
                for p in t['players']:
                    pid=p['id']
                    stat=stats.get(pid) or manual.get(p['name'])
                    takes=wf.cached(work,p)
                    try:
                        height=dimensions(takes[0][0])[1] if takes else 0
                    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError):
                        height=0
                    group.append(dict(id=pid,name=p['name'],rounds=[e['round'] for e in p['deaths']],
                                      cached=bool(takes),height=height,kad=stat[:3] if stat else [p['k'],p['a'],p['d']],
                                      rating=stat[-1] if stat else None,
                                      icon=encode_png(icons[pid]) if pid in icons else '',
                                      photo=_picture(_custom(self.project,p))))
                teams.append(dict(score=t['score'],players=group))
            if board and board['rows'][0]['id'] not in {p['id'] for p in teams[0]['players']}:
                teams.reverse()
            state['match']=dict(name=self.source,map=data['map'],teams=teams,
                                 board=board,manual=bool(manual))
        return state

    def _file(self,path):
        token=uuid.uuid4().hex
        self.outputs[token]=path
        return {'url':'/api/output?id='+token,'name':path.name}

    def _photo(self,p,opts):
        return None if opts.get('avatar')=='auto' else _custom(self.project,p)

    def get(self,route,q):
        if route=='job':
            return self.job
        with self.lock:
            if route=='state':
                return self.state()
            if route=='map' and q.get('id') in self.maps:
                return self.maps[q['id']]
            if route=='output' and q.get('id') in self.outputs:
                return self.outputs[q['id']]
            if route=='song' and q.get('id') in self.songs:
                return self.songs[q['id']]
            if route=='preview':
                self._require(q)
                p=self._player(q) if q.get('player') else None
                photo=self._photo(p,q) if p else None
                buf=BytesIO()
                slate(self.project[0],p,photo).save(buf,'PNG',compress_level=2)
                return buf.getvalue()
            raise ValueError('素材不可用，请刷新页面。')

    def _demo_file(self,name,temp,digest):
        # Use the same workspace as the 5E download when given a second
        # copy of the same file. No filename-only cache hits.
        paths=sorted(recent(),key=lambda f:f.name!=name)
        for p in paths:
            if p.suffix.lower()==temp.suffix and p.stat().st_size==temp.stat().st_size and _fingerprint(p)==digest:
                return p
            if temp.suffix=='.dem' and p.suffix.lower()=='.zip':
                raw=WORK/key(p)/'match.dem'
                if raw.is_file() and raw.stat().st_size==temp.stat().st_size and _fingerprint(raw)==digest:
                    return p
        folder=WORK/'imports'
        folder.mkdir(exist_ok=True)
        path=folder/(digest+temp.suffix)
        if not path.exists():
            temp.replace(path)
        return path

    def upload(self,kind,name,temp,digest,params):
        with self.lock:
            self._available()
            if kind=='demo':
                return self._choose(self._demo_file(name,temp,digest),name)
            self._require(params)
            if kind=='photo':
                _custom(self.project,self._player(params),temp)
                return self._changed()
            if kind=='music':
                dest=MUSIC/name
                if dest.exists() and _fingerprint(dest)!=digest:
                    dest=MUSIC/(Path(name).stem+'-'+digest[:10]+temp.suffix)
                if not dest.exists():
                    temp.replace(dest)
                state=self._changed()
                state['track']=key(dest)
                return state
            if kind=='board':
                sheet=read_sheet(temp,self.project[0])
                self.draft=sheet
                if sheet['warnings'] or any(r['weak'] for r in sheet['rows']):
                    self.version=uuid.uuid4().hex
                    return dict(version=self.version,draft=sheet)
                save_sheet(self.project,sheet)
                self.draft=None
                return self._changed()
            raise ValueError('不支持该素材格式。')

    def post(self,route,body):
        with self.lock:
            self._available()
            if route=='quit':
                return {'ok':True}
            if route=='folder':
                os.startfile(OUTPUT)
                return {'ok':True}
            if route=='choose':
                path=self.files.get(body.get('id'))
                if path is None:
                    raise ValueError('此场比赛已不在最近列表，请手动选择。')
                return self._choose(path,path.name)
            self._require(body)
            if route=='reset':
                save_sheet(self.project,None)
                self.draft=None
                return self._changed()
            if route=='apply':
                sheet=self.draft if body.get('draft') else self.project[0].get('board')
                if not sheet or not body.get('rows'):
                    raise ValueError('请先导入 5E 全场截图。')
                save_sheet(self.project,checked(sheet,self.project[0],body['rows']))
                self.draft=None
                return self._changed()
            p=self._player(body)
            photo=self._photo(p,body)
            if route=='cover':
                path=Path(str(output_stem(p))+'-战绩.png')
                slate(self.project[0],p,photo).save(path)
                return self._file(path)
            if route=='render':
                refresh=body.get('refresh',False)
                height=body.get('height',720)
                if type(refresh) is not bool or str(height) not in map(str,EXPORT_SIZES):
                    raise ValueError('请检查重录选项，分辨率请选择 720p、1080p 或 1440p。')
                if (refresh or not wf.cached(self.project[2],p)) and body.get('allow_record') is not True:
                    raise ValueError('需要重新录制，请确认可以打开 CS2。')
                track=body.get('track')
                if track and track not in self.songs:
                    raise ValueError('配乐文件不可用，请重新选择。')
                try:
                    if str(body.get('beats',10)) not in ('8','10','12'):
                        raise ValueError()
                    args=dict(allow_record=body.get('allow_record') is True,refresh=refresh,height=int(height),
                              music=self.songs.get(track),music_start=float(body.get('offset',0)),
                              game=float(body.get('volume',34))/100,bpm=float(body.get('bpm',126)),
                              beats=int(body.get('beats',10)),photo=photo,auto_avatar=photo is None)
                    timeline(p['deaths'],args['bpm'],args['beats'])
                    if not 0<=args['game']<=1 or not 0<=args['music_start']<=3600:
                        raise ValueError()
                except (ValueError,TypeError,OverflowError):
                    raise ValueError('请检查速度、拍数、原声音量和音乐起点。') from None
                self.job={'status':'running','text':'准备素材','player':p['id'],'percent':0}
                threading.Thread(target=self._render,args=(self.project,p,args),daemon=False).start()
                return self.job
            raise ValueError('未知操作。')

    def _render(self,project,p,opts):
        def report(s):
            progress=re.search(r'(\d+)%',s)
            self.job={'status':'running','text':s,'player':p['id'],
                      'percent':int(progress[1]) if progress else 0}
        try:
            out=wf.produce(project,p,report,**opts)
            with self.lock:
                self.job=dict(status='done',text='已生成视频',player=p['id'],percent=100,
                              video=self._file(out),cover=self._file(out.with_suffix('.png')))
        except Exception as e:
            (WORK/'last-error.log').write_text(traceback.format_exc(),encoding='utf8')
            self.job={'status':'error','player':p['id'],'text':str(e)[:500]}
