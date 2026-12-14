"""Remember a card portrait locally for each SteamID, never for a nickname."""
from hashlib import sha256
from pathlib import Path
from PIL import Image
import re
from .inputs import ROOT, local, IMAGES

DIR=ROOT/'avatars'

def _pref(player):
    sid=str(player.get('id',''))
    if not re.fullmatch('[0-9]{1,22}',sid):
        raise ValueError("没有有效的玩家 ID")
    return DIR/(sid+'.txt')

def portrait(player):
    try:
        name=_pref(player).read_text(encoding='utf8').strip()
        p=(DIR/name).resolve()
        if name and p.parent==DIR.resolve() and p.is_file() and p.suffix.lower() in IMAGES:
            return p
    except (OSError,ValueError):
        pass
    return None

def remember(player,path):
    DIR.mkdir(exist_ok=True)
    pref=_pref(player)
    name=''
    if path:
        p=local(path,IMAGES)
        if p.stat().st_size>32*1024*1024:
            raise ValueError("头像请使用小于 32 MB 的图片。")
        with Image.open(p) as im:
            if im.width*im.height>36_000_000:
                raise ValueError("头像分辨率过大，请先缩小图片。")
            im.verify()
        if p.parent==DIR.resolve():
            name=p.name
        else:
            data=p.read_bytes()
            name=sha256(data).hexdigest()[:24]+p.suffix.lower()
            if not (DIR/name).exists():
                (DIR/name).write_bytes(data)
    temp=pref.with_suffix('.new')
    temp.write_text(name,encoding='utf8')
    temp.replace(pref)
    return DIR/name if name else None
