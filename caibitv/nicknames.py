"""Visual prefix comparison against the nicknames in this Demo. No OCR service."""
from functools import lru_cache
from pathlib import Path
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _shape(mask):
    box = mask.point(lambda n: 255 if n >= 85 else 0).getbbox()
    if not box or box[3]-box[1] < 3:
        return None
    text = mask.crop(box)
    a = np.asarray(text.resize((100, 20), Image.Resampling.BILINEAR), dtype=np.float32)
    norm = (a-a.mean()).reshape(-1)
    return text.width/text.height, norm / max(1., float(np.linalg.norm(norm)))


@lru_cache(maxsize=8)
def _font(name, px):
    return ImageFont.truetype(str(Path(os.getenv('WINDIR','C:/Windows'))/'Fonts'/name), px)


@lru_cache(maxsize=100)
def _templates(name):
    """The visible text can end at any prefix before a 5E ellipsis."""
    templates=[]
    fonts=('arialbd.ttf','msyhbd.ttc') if name.isascii() else ('msyhbd.ttc',)
    for file in fonts:
        try:
            face=_font(file,18)
        except OSError:
            continue
        for end in range(min(2,len(name)),min(22,len(name))+1):
            prefix=name[:end].strip()
            if not prefix:
                continue
            if face.getlength(prefix)>206:
                break
            for suffix in (('',) if end==len(name) else ('...', '…')):
                mask=Image.new('L',(285,48))
                ImageDraw.Draw(mask).text((4,4),prefix+suffix,font=face,fill=255)
                shape=_shape(mask)
                if shape:
                    templates.append((end,*shape))
    return templates


def name_scores(crop, names):
    """Return a soft affinity for each Demo nickname, including truncated tags."""
    gray=np.asarray(crop.convert('RGB'), dtype=np.int16).min(2)
    mark=Image.fromarray(np.clip((gray-40)*1.2,0,255).astype('uint8'))
    shape=_shape(mark)
    if shape is None:
        return [0.]*len(names)
    aspect, vec=shape
    scores=[]
    for name in names:
        best=0.
        for _,ratio,ref in _templates(str(name).strip()[:48]):
            relative=min(aspect,ratio)/max(aspect,ratio)
            if relative<.67:
                continue
            score=float(vec@ref) - .45*(1-relative)
            best=max(best,score)
        scores.append(best)
    return scores
