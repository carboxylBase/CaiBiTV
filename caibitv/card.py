"""Broadcast-style scorecard with optional 5E statistics and portraits."""
import base64
from functools import lru_cache
from pathlib import Path
import os
import io
import re
import subprocess

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter
from .board_layout import locate
from .inputs import ROOT

W, H = 1920, 1080
INK, BLUE, GREEN, RED = '#2b3642', '#38709a', '#138624', '#dd3326'
MUTED = '#747e87'
GRID = '#d0d2d6'

@lru_cache(maxsize=128)
def face(size, style):
    file = {'b':'arialbd.ttf','r':'arial.ttf','c':'msyhbd.ttc','z':'msyh.ttc','n':'bahnschrift.ttf'}[style]
    try:
        return ImageFont.truetype(str(Path(os.getenv("WINDIR","C:/Windows"))/'Fonts'/file),size)
    except OSError:
        return ImageFont.truetype("DejaVuSans.ttf",size)

def banner(name, still):
    bg = None
    if re.fullmatch(r'[a-z0-9_-]+',name):
        try:
            with Image.open(ROOT/'maps'/f'{name}.png') as art:
                bg=art.convert('RGB')
        except OSError:
            pass
    if bg is None and still:
        import imageio_ffmpeg
        try:
            frame=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-nostdin','-loglevel','error',
                '-ss','2','-i',str(still),'-frames:v','1','-f','image2pipe','-vcodec','png','pipe:1'],
                capture_output=True,timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            bg=Image.open(io.BytesIO(frame.stdout)).convert('RGB')
        except (OSError, subprocess.SubprocessError):
            pass
    w,h=1136,120
    art=ImageOps.fit(bg,(w,h),centering=(.5,.42)) if bg else Image.new('RGB',(w,h),'#40626d')
    art=Image.blend(art,Image.new('RGB',art.size,'#10202c'),.25)
    mask=Image.new('L',(w,1))
    mask.putdata([round(15+182*(1-abs(x*2/w-1)**1.45)) for x in range(w)])
    art.paste('#419500',(0,19,w,h-19),mask.resize((w,h-38)))
    return art

def _board_rows(match):
    rows=(match.get('board') or {}).get('rows')
    if rows:
        return rows
    if match.get('five'):
        ids={p['name']:str(p['id']) for t in match['teams'] for p in t['players']}
        return [{'id':ids[name],'stats':stats} for name,stats in match['five'].items() if name in ids]
    return []


def icons_for(match):
    """Return screenshot portraits by SteamID. Nicknames need not be unique."""
    rows=_board_rows(match)
    icons={}
    if (match.get('board') or {}).get('rows'):
        for row in rows:
            encoded=row.get('icon')
            if not encoded or len(encoded)>1024*1024:
                continue
            try:
                with Image.open(io.BytesIO(base64.b64decode(encoded,validate=True))) as src:
                    if max(src.size)<=1024:
                        icons[str(row['id'])]=src.convert('RGB')
            except (OSError,ValueError,TypeError,Image.DecompressionBombError):
                continue
    elif rows and match.get('five_image'):
        try:
            with Image.open(match['five_image']) as src:
                boxes=locate(src)['rows']
                if len(boxes)==len(rows):
                    for row,box in zip(rows,boxes):
                        icons[str(row['id'])]=src.crop(box['avatar']).convert('RGB')
        except (OSError,ValueError,Image.DecompressionBombError):
            # A missing legacy reference must not discard hand-entered data.
            pass
    return icons


def _table(match):
    """Order the Demo teams and their scores by their screenshot position."""
    teams=match['teams']
    rows=_board_rows(match)
    order=[0,1]
    stats={str(row['id']):row['stats'] for row in rows}
    if rows:
        teams_by_id={str(p['id']):i for i,t in enumerate(teams) for p in t['players']}
        if len(rows)!=len(stats) or set(stats)!=set(teams_by_id):
            raise ValueError('计分板与比赛的玩家不一致，请核对截图和玩家匹配。')
        order.sort(key=lambda i:next(n for n,key in enumerate(stats) if teams_by_id[key]==i))
        rank={key:n for n,key in enumerate(stats)}
        teams=[dict(teams[i],players=sorted(teams[i]['players'],key=lambda p:rank[str(p['id'])]))
               for i in order]
    halves=[[pair[i] for i in order] for pair in match.get('halves',[])]
    first=(match.get('first_sides') or ['T','CT'])[order[0]]
    return teams,halves,first,stats


def _portrait_tile(icon):
    """Enlarge a small circular avatar against a softly tinted matte."""
    big=ImageOps.fit(icon,(398,398),method=Image.Resampling.BICUBIC)
    tile=Image.blend(big.filter(ImageFilter.GaussianBlur(44)),
                     Image.new('RGB',big.size,'#0d2441'),.72)
    art=ImageOps.fit(icon,(322,322),method=Image.Resampling.LANCZOS)
    mask=Image.new('L',(1288,1288))
    ImageDraw.Draw(mask).ellipse((0,0,1287,1287),fill=255)
    mask=mask.resize(art.size,Image.Resampling.LANCZOS)
    tile.paste(art,(38,38),mask)
    return tile


def figures(p, stats):
    if stats:
        k,a,d,hs,adr,op,mks,clutch,rws,swing,rating=stats
        def fmt(value,spec=''):
            return format(value,spec) if value is not None else '–'
        return [' / '.join(fmt(v) for v in (k,a,d)),fmt(hs,'.0%'),fmt(op),fmt(mks),
                fmt(clutch),fmt(adr,'.2f'),fmt(rws,'.2f'),fmt(swing,'+.2f'),fmt(rating,'.2f')],rating
    val=lambda key: p[key] if p.get(key) is not None else '–'
    ratio=p['k']/p['d'] if p['d'] else None
    return [f"{p['k']} / {p['a']} / {p['d']}",val('hs'),val('op_k'),val('op_d'),
            val('mks'),val('clutch'),f"{val('kast')}%" if p.get('kast') is not None else '–',
            val('adr'),f'{ratio:.2f}' if ratio is not None else '–'],ratio

def slate(match,target=None,photo=None,still=None):
    img=Image.new('RGB',(W,H),'#e5e8ec')
    draw=ImageDraw.Draw(img)
    def text(x,y,value,size,color=INK,style='b',anchor='mm',limit=0):
        value=str(value)
        if not value.isascii():
            style='z' if style=='r' else 'c'
        font=face(size,style)
        while limit and draw.textlength(value,font=font)>limit and size>17:
            size-=1
            font=face(size,style)
        if limit and draw.textlength(value,font=font)>limit:
            while value and draw.textlength(value+'…',font=font)>limit:
                value=value[:-1]
            value+='…'
        draw.text((x,y),value,font=font,fill=color,anchor=anchor)
    def panel(x,y,w,h):
        shadow=Image.new('L',(w+32,h+32))
        ImageDraw.Draw(shadow).rectangle((16,20,w+16,h+20),fill=58)
        img.paste('#15202d',(x-16,y-16,x+w+16,y+h+16),shadow.filter(ImageFilter.GaussianBlur(4)))
        draw.rectangle((x,y,x+w,y+h),fill='white',outline=GRID)
    def badge(x,y,r,i):
        tile=Image.new('RGBA',(160,160))
        d=ImageDraw.Draw(tile)
        c=['#7652bf','#23834c'][i]
        d.polygon([(80,2),(151,24),(144,100),(80,158),(16,100),(9,24)],fill=c)
        d.line([(26,37),(80,20),(134,37)],fill='#ffffffaa',width=5)
        d.text((80,81),'AB'[i],anchor='mm',font=face(88,'b'),fill='white')
        tile=tile.resize((2*r,2*r),Image.Resampling.LANCZOS)
        img.paste(tile,(x-r,y-r),tile)
    teams,halves,first,stats=_table(match)
    five=bool(stats)
    icons=icons_for(match)
    target_id=str(target['id']) if target else None
    if target and photo:
        with Image.open(photo) as im:
            photo_img=ImageOps.fit(ImageOps.exif_transpose(im).convert('RGB'),(398,398),
                                    centering=(.3 if im.size==(201,178) else .5,.5))
            img.paste(photo_img,(150,364))
    elif target_id in icons:
        img.paste(_portrait_tile(icons[target_id]),(150,364))
    elif target:
        draw.rectangle((150,364,547,761),fill='#173754')
        draw.ellipse((193,407,504,718),outline='#8faec7',width=4)
        text(349,563,target['name'][:2].upper(),124,'white',limit=255)
    if target:
        text(349,801,target['name'],64,'#2467a8',limit=421)
    if target_id in stats and stats[target_id][-1] is not None:
        rating=stats[target_id][-1]
        color=GREEN if rating>=1.1 else RED if rating<.90 else INK
        label='Rating+'
        value=f'{rating:.2f}'
        width=draw.textlength(label,font=face(35,'b'))+16+draw.textlength(value,font=face(55,'b'))
        text(349-width/2,865,label,35,'#475564','b','lm')
        text(349+width/2,865,value,55,color,'b','rm')
    panel(616,44,1136,241)
    name=match['map'].lower()
    img.paste(banner(name,still),(616,44))
    title={'de_dust2':'Dust II','de_cbble':'Cobblestone'}.get(name,name.split('_',1)[-1].replace('_',' ').title())
    text(1186,107,title,43,'#192714',limit=870)
    text(1184,104,title,43,'white',limit=870)
    for i,t in enumerate(teams):
        win=t['score']>teams[1-i]['score']
        x,anchor=(719,'lm') if i==0 else (1649,'rm')
        badge(666 if i==0 else 1702,223,36,i)
        text(x,203,'TEAM-'+'AB'[i],36,INK if win else MUTED,'b' if win else 'r',anchor)
        text(x,254,t['score'],38,GREEN if win else RED if t['score']!=teams[1-i]['score'] else MUTED,'b',anchor)
    draw.rounded_rectangle((1129,175,1239,227),radius=7,outline='#c7cbd0',width=2)
    text(1184,201,'STATS',29,MUTED)
    if halves:
        chunks=[('(',INK)]
        for j,(a,b) in enumerate(halves[:4]):
            if j: chunks.append(('; ',INK))
            colors=('#dca033','#287fc4')[::1 if (j%2==0)==(first=='T') else -1]
            chunks.extend([(str(a),colors[0]),(':',INK),(str(b),colors[1])])
        chunks.append((')',INK))
        size=32 if len(halves)<=2 else 24
        x=1184-sum(draw.textlength(v,font=face(size,'r')) for v,c in chunks)/2
        for v,c in chunks:
            text(x,253,v,size,c,'r','lm')
            x+=draw.textlength(v,font=face(size,'r'))
    headers=(['K / A / D','HS%','OpK','MKs','1vsX','ADR','RWS','Swing','Rating+'] if five else
             ['K / A / D','HS','OpK','OpD','MKs','1vsX','KAST','ADR','K/D'])
    edges=[574,932,1074,1152,1223,1293,1372,1477,1567,1679,1796]
    centers=[(a+b)//2 for a,b in zip(edges[1:],edges[2:])]
    for i,t in enumerate(teams):
        y0=308+390*i
        rows=t['players']
        step=358/(len(rows)+1)
        panel(574,y0,1222,358)
        draw.rectangle((574,y0,1796,y0+round(step)),fill='#f7f7f9')
        badge(604,y0+round(step/2),20,i)
        text(638,y0+step/2,'TEAM-'+'AB'[i],25,INK,'b','lm')
        for c,x in enumerate(centers):
            if five and c==8:
                text(x,y0+step/2-7,headers[c],23)
                text(x,y0+step/2+14,'5E',16,MUTED)
            else:
                text(x,y0+step/2,headers[c],22)
        for j,p in enumerate(rows):
            y=y0+round((j+1)*step)
            bottom=y0+round((j+2)*step)
            sid=str(p['id'])
            selected=sid==target_id
            draw.rectangle((574,y,1796,bottom),fill='#accbec' if selected else '#f6f7f9' if j%2 else 'white')
            if selected:
                draw.rectangle((576,y,582,bottom-1),fill='#165893')
            cy=(y+bottom)//2
            if sid in icons:
                mask=Image.new('L',(144,144))
                ImageDraw.Draw(mask).ellipse((2,2,141,141),fill=255)
                icon=ImageOps.fit(icons[sid],(36,36),method=Image.Resampling.LANCZOS)
                img.paste(icon,(585,cy-18),mask.resize((36,36),Image.Resampling.LANCZOS))
            else:
                text(604,cy,f'{j+1:02}',20,MUTED,'n')
            text(635,cy,p['name'],24,'#103b69' if selected else BLUE,'b' if selected else 'r','lm',284)
            values,metric=figures(p,stats.get(sid))
            for col,(x,v) in enumerate(zip(centers,values)):
                color='#132f4a' if selected else INK
                if col==8 and metric is not None:
                    color=GREEN if metric>=1.1 else RED if metric<.90 else INK
                if selected and col==8:
                    color='#096528' if color==GREEN else '#b91c15' if color==RED else INK
                text(x,cy,v,24,color,'b' if selected or col==8 else 'r',limit=edges[col+2]-edges[col+1]-7)
        for x in edges:
            draw.line((x,y0,x,y0+358),fill=GRID,width=2)
        for j in range(len(rows)+2):
            y=y0+round(j*step)
            draw.line((574,y,1796,y),fill=GRID,width=2)
    if target is None:
        # Keep the same geometry and shadows, center the scoreboard as a unit.
        centered=Image.new('RGB',img.size,'#e5e8ec')
        centered.paste(img,(-225,0))
        return centered
    return img
