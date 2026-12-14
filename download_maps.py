"""Fetch public CS2 project backdrops, pinned to a reviewed snapshot."""
import hashlib
import json
import re
import io
from pathlib import Path
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
from caibitv.inputs import ROOT

REPO='ghostcap-gaming/cs2-map-images'
REF='2b24f0bef2977698a168a1b52c8e2f50fcbf32e3'
DIR=ROOT/'maps'

def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'CaiBiTV-MapHeaders'})
    for i in range(3):
        try:
            with urllib.request.urlopen(req,timeout=18) as r:
                return r.read(4000000)
        except OSError:
            if i==2:raise
            time.sleep(1+i)

def one(item):
    name=Path(item["path"]).name
    path=DIR/name
    if path.exists():return name
    try:
        data=fetch('https://raw.githubusercontent.com/'+REPO+'/'+REF+'/'+item["path"])
        if hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()!=item["sha"]:
            raise ValueError("content mismatch")
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ('PNG','JPEG','WEBP') or im.width>4096 or im.height>4096: raise ValueError("invalid image")
            im.verify()
        with path.open('xb') as f:f.write(data)
        print(name,len(data),flush=True)
        return name
    except Exception as err:
        print(name,err,flush=True)
        return None

if __name__=='__main__':
    DIR.mkdir(exist_ok=True)
    data=json.loads(fetch(f'https://api.github.com/repos/{REPO}/git/trees/{REF}?recursive=1'))
    items=[a for a in data["tree"] if re.fullmatch(r'cs2/(?:de|cs|ar)_[a-z0-9_]+\.png',a['path']) and 0<a.get('size',0)<2500000]
    items.sort(key=lambda x:(not x['path'].endswith('/de_nuke.png'),x['path']))
    print(f'{len(items)} maps',flush=True)
    with ThreadPoolExecutor(4) as pool:
        files=[f for f in pool.map(one,items[:80]) if f]
    print(len(files),'available')
