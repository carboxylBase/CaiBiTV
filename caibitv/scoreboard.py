"""Import the dark 5E 全部 scoreboard offline. Never replace demo events."""
import base64
from io import BytesIO
import json
import math
from pathlib import Path
from PIL import Image, ImageOps
from .board_layout import locate
from .digits import read_cell
from .roster_match import match_rows

FIELDS = ('kad', 'hs', 'adr', 'ops', 'rws', 'swing', 'rating')
LABELS = ('击杀', '助攻', '死亡', '爆头率', 'ADR', '首杀', '多杀', '残局', 'RWS', 'Swing', 'Rating+')
LIMITS = ((0, 999), (0, 999), (0, 999), (0, 1), (0, 999.99), (0, 999),
          (0, 999), (0, 999), (0, 100), (-999, 999), (0, 9.99))
INTEGER = {0, 1, 2, 5, 6, 7}
FILENAME = 'scoreboard-v1.json'


def encode_png(im):
    buf=BytesIO()
    im.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode('ascii')


def _valid(value, j):
    return (type(value) in (int,float) and LIMITS[j][0] <= value <= LIMITS[j][1] and math.isfinite(value) and
            (j not in INTEGER or int(value)==value))


def _read(im, boxes):
    values, weak = [], []
    for key in FIELDS:
        found, quality=read_cell(im.crop(boxes[key]),key)
        count=3 if key in ('kad','ops') else 1
        if len(found)!=count:
            found=[None]*count
        for value in found:
            j=len(values)
            if quality<.73 or not _valid(value,j):
                weak.append(j)
            values.append(value)
    return {
        'stats':values, 'weak':weak,
        'icon':encode_png(im.crop(boxes['avatar'])),
        'tag':encode_png(im.crop(boxes['name'])),
    }


def read_sheet(path, match):
    try:
        with Image.open(path) as src:
            if src.width*src.height>24_000_000:
                raise ValueError('截图过大，请只截取 5E 计分板。')
            im=ImageOps.exif_transpose(src).convert('RGB')
    except (OSError,Image.DecompressionBombError) as e:
        raise ValueError('无法读取图片，请上传原始 PNG 或 JPG。') from e
    names=[p['name'] for t in match['teams'] for p in t['players']]
    boxes=locate(im,names)
    rows=[_read(im,row) for row in boxes['rows']]
    assigned,warnings=match_rows(match,[r['stats'] for r in rows],boxes['name_scores'])
    for r,p in zip(rows,assigned,strict=True):
        r['id']=p['id']
    teams=match['teams']
    a={p['id'] for p in teams[0]['players']}
    if len(a.intersection(r['id'] for r in rows[:5])) not in (0,5):
        warnings.append('截图内的队伍顺序与 Demo 不一致，请检查昵称。')
    scores=[read_cell(im.crop(box),'score') for box in boxes['scores']]
    if len(scores)==2 and all(v and q>.75 for v,q in scores):
        if sorted(v[0] for v,q in scores)!=sorted(t['score'] for t in teams):
            warnings.append('截图比分和 Demo 有出入，封面比分以 Demo 为准，请核对场次。')
    return {'rows':rows,'warnings':warnings}


def checked(sheet, match, changes=None):
    """Only editable numbers and ID assignment come from the client."""
    roster={p['id'] for t in match['teams'] for p in t['players']}
    if not isinstance(sheet,dict) or not isinstance(sheet.get('rows'),list) or any(
            not isinstance(r,dict) or not isinstance(r.get('icon'),str) for r in sheet['rows']):
        raise ValueError('战绩单缺少头像，请重新导入截图。')
    edits=sheet['rows'] if changes is None else changes
    if not isinstance(edits,list) or len(edits)!=10 or len(sheet['rows'])!=10:
        raise ValueError('需要十名玩家的战绩。')
    rows=[]
    for i,(row,edit) in enumerate(zip(sheet['rows'],edits,strict=True)):
        if not isinstance(edit,dict) or not isinstance(edit.get('id'),str) or edit['id'] not in roster:
            raise ValueError('请选择本场的玩家。')
        stats=edit.get('stats')
        if not isinstance(stats,list) or len(stats)!=11:
            raise ValueError(f'第 {i+1} 行数据不完整。')
        for j,v in enumerate(stats):
            if not _valid(v,j):
                raise ValueError(f'请核对第 {i+1} 行的{LABELS[j]}，爆头率应是 0 到 1 的小数。')
        rows.append({'id':edit['id'],'icon':row['icon'],'tag':row.get('tag',''),
                     'stats':[int(v) if j in INTEGER else round(v,2) for j,v in enumerate(stats)]})
    if {r['id'] for r in rows}!=roster or len(roster)!=10:
        raise ValueError('玩家重复或缺失，请确保每个人只出现一次。')
    if {r['id'] for r in rows[:5]} not in [{p['id'] for p in t['players']} for t in match['teams']]:
        raise ValueError('前五行和后五行应分别属于两支队伍，请检查玩家。')
    return {'rows':rows}


def restore(match, workspace):
    file=workspace/FILENAME
    if not file.is_file():
        return False
    sheet=json.loads(file.read_text('utf8'))
    if sheet is not None:
        match['board']=checked(sheet,match)
    else:
        match.pop('board',None)
    return True


def save_sheet(project, sheet):
    match,_,workspace=project
    sheet=checked(sheet,match) if sheet is not None else None
    file=workspace/FILENAME
    tmp=file.with_suffix('.tmp')
    tmp.write_text(json.dumps(sheet,ensure_ascii=False),encoding='utf8')
    tmp.replace(file)
    # A deliberate reset hides even the old manual sheet without deleting it.
    for key in ('five','five_image','board'):
        match.pop(key,None)
    if sheet:
        match['board']=sheet
