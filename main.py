import argparse
from caibitv.inputs import recent, MUSIC, newest, AUDIO, ensure_dirs
from caibitv.workflow import load, players, produce

def main():
    ensure_dirs()
    p=argparse.ArgumentParser(description="彩笔 TV · 5E Demo 阵亡合集")
    p.add_argument("source",nargs="?",help="5E .zip or .dem")
    p.add_argument("--list",action="store_true",help="只解析比赛，列出玩家战绩")
    p.add_argument("--player",help="玩家昵称或 SteamID64")
    p.add_argument("--music",help="本地音频；省略时使用原创伴奏")
    p.add_argument("--music-start",type=float,default=0)
    p.add_argument("--bpm",type=float,default=126)
    p.add_argument("--beats",type=int,choices=[8,10,12],default=10)
    p.add_argument("--game",type=float,default=.34)
    p.add_argument("--shift",type=float,default=0)
    p.add_argument("--photo")
    p.add_argument("--intro")
    p.add_argument("--folder",help="已录制片段目录，每次阵亡一个视频，按数字文件名顺序")
    p.add_argument("--tail",type=float,default=1.5)
    p.add_argument("--refresh",action="store_true",help="重新启动游戏录制")
    opts=vars(p.parse_args())
    name=opts.pop('player')
    listing=opts.pop('list')
    source=opts.pop('source')
    if not name and not listing:
        from caibitv.ui import launch
        launch(source)
        return
    if not source:
        files=recent()
        if not files: p.error('未发现最近的 5E Demo。')
        source=files[0]
    project=load(source)
    roster=players(project[0])
    if listing:
        for t in project[0]['teams']:
            print(t['name'],t['score'])
            for u in t['players']:
                print(f"{u['name']}    {u['k']}/{u['d']}/{u['a']}    ADR {u['adr']}    {u['id']}")
        return
    matches=[u for u in roster if name in (u['id'],u['name'])]
    if len(matches)!=1: p.error('玩家不存在或昵称重复，请使用 --list 查看 SteamID64。')
    print(produce(project,matches[0],**opts))

if __name__=="__main__":
    main()
