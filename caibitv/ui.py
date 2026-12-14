"""Native, offline desktop interface. No localhost server or uploads."""
import os
import queue
import time
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageOps

from .card import slate
from .inputs import ROOT, OUTPUT, MUSIC, WORK, newest, recent, AUDIO, IMAGES, DEMOS
from .workflow import cached, load, players, produce
from .edit import timeline
from .recorder import find_csdm
from .portraits import portrait, remember

BG='#101316'
PANEL='#191e23'
EDGE='#2d343b'
SUB='#a5b0b8'
FG='#f3f6f7'
LIME='#c2f45e'
ACC='#91daca'
FONT='Microsoft YaHei UI'
BUTTERFLY=MUSIC/'Swingrowers - Butterfly.mp3'
BUTTERFLY_OFFSET='0.305'

class Studio:
    def __init__(self,root,source=None):
        self.r=root
        root.title('彩笔 TV    /    CS2 个人阵亡合集')
        self.scale=min(1.45,(root.winfo_screenwidth()-44)/1080,(root.winfo_screenheight()-88)/720)
        u=self.u
        root.geometry(f'{u(1080)}x{u(720)}')
        root.resizable(False,False)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.busy=False
        self.project=None
        self.player=None
        self.out=None
        self.events=queue.Queue()
        self.controls=[]
        self.paths={k:None for k in ['music','photo','intro','folder']}
        self.files={}
        st=ttk.Style()
        st.theme_use('clam')
        st.configure('TCombobox',fieldbackground=EDGE,foreground=FG,
                     background=EDGE,arrowcolor=FG,darkcolor=EDGE,lightcolor=EDGE,
                     bordercolor=EDGE,padding=u(5),selectforeground=FG,selectbackground=EDGE)
        st.map('TCombobox',fieldbackground=[('readonly',EDGE)],foreground=[('readonly',FG)],
               bordercolor=[('focus',ACC)],background=[('active','#3d444b')])
        root.option_add('*TCombobox*Listbox.font',(FONT,-u(13)))
        root.option_add('*TCombobox*Listbox.selectBackground','#245746')
        st.configure('lime.Horizontal.TProgressbar',background=LIME,troughcolor=EDGE,
                     lightcolor=LIME,darkcolor=LIME,bordercolor=EDGE)
        self.frame(26,25,6,32,LIME)
        self.label('彩笔 TV',44,18,144,44,26,FG,True,BG)
        self.label('CS2   /   个人阵亡合集',186,26,236,30,14,SUB,False,BG)
        self.label('●   本地剪辑',732,22,140,34,13,ACC,False,BG,'e')
        self.button('打开成片目录  ↗',894,21,158,37,lambda:os.startfile(OUTPUT),active=True)
        self.frame(26,79,640,552,PANEL)
        self.frame(684,79,368,552,PANEL)
        self.label('01    比赛录像',46,93,200,32,15,FG,True)
        self.source_label=self.label('请选择 5E 压缩包或 Demo',46,127,460,27,13,SUB)
        self.button('选择录像…',521,100,124,40,self.browse)
        self.preview=self.label('载入比赛后，在这里预览战绩片头',46,169,600,337,15,SUB,False,'#111519','center')
        self.mapline=self.label('片头预览',46,515,425,30,14,FG,True)
        self.cache_label=self.label('',465,515,179,30,12,ACC,False,PANEL,'e')
        self.strip=tk.Canvas(root,bg=PANEL,highlightthickness=0)
        self.place(self.strip,46,550,600,40)
        self.stats=self.label('从左到右依次为片头和阵亡所在回合',46,589,600,26,12,SUB)
        self.label('02    选择主角',704,93,220,32,15,FG,True)
        self.roster=self.combo(704,134,328,[])
        self.roster.bind('<<ComboboxSelected>>',self.update)
        self.label('03    配乐与节奏',704,187,220,29,15,FG,True)
        self.files['music']=self.button('原创电摇  ·  下班打卡',704,226,283,36,lambda:self.select('music'),size=13)
        self.button('×',995,226,37,36,lambda:self.clear('music'),size=18)
        self.label('速度 BPM',704,274,93,25,12,SUB)
        self.label('单段拍数',814,274,98,25,12,SUB)
        self.label('音乐起点 / 秒',925,274,109,25,12,SUB)
        self.bpm=self.entry(704,304,96,'126')
        self.beats=self.combo(814,304,96,['8','10','12'])
        self.beats.current(1)
        self.beats.bind('<<ComboboxSelected>>',self.update)
        self.music_start=self.entry(925,304,107,'0')
        self.label('游戏音量',704,350,100,28,12,SUB)
        self.vol=self.label('34%',976,350,56,28,12,FG,False,PANEL,'e')
        self.volume=tk.Scale(root,from_=0,to=100,orient=tk.HORIZONTAL,showvalue=False,
                    bg=PANEL,fg=LIME,troughcolor=EDGE,activebackground=ACC,highlightthickness=0,
                    sliderrelief='flat',relief='flat',bd=0,width=u(12),sliderlength=u(20),
                    command=lambda v:self.vol.configure(text=f'{v}%'))
        self.place(self.volume,704,377,328,21)
        self.volume.set(34)
        self.controls.append(self.volume)
        self.frame(704,414,328,1,EDGE)
        self.label('04    片头与素材',704,427,220,29,15,FG,True)
        self.empty={'photo':'玩家照片','intro':'整张战绩截图','music':'原创电摇  ·  下班打卡','folder':'使用已录视频目录'}
        for k,x,w in [('photo',704,152),('intro',865,167)]:
            self.files[k]=self.button(self.empty[k],x,464,w-31,35,lambda key=k:self.select(key),size=12)
            self.button('×',x+w-28,464,28,35,lambda key=k:self.clear(key))
        self.files['folder']=self.button(self.empty['folder'],704,512,283,35,lambda:self.select('folder'),size=12)
        self.button('×',995,512,37,35,lambda:self.clear('folder'))
        self.redo=tk.BooleanVar(value=False)
        redo=tk.Checkbutton(root,text='忽略缓存，重新录制',variable=self.redo,
            bg=PANEL,fg=SUB,selectcolor=BG,activebackground=PANEL,activeforeground=FG,
            font=(FONT,-u(12)),highlightthickness=0,anchor='w',command=self.update)
        self.place(redo,700,561,208,32)
        self.controls.append(redo)
        self.button('更多设置',932,558,100,34,self.more,size=12)
        self.tail='1.5'
        self.shift='0'
        self.status=self.label('选择比赛后可预览战绩卡',26,646,640,32,14,FG,False,BG)
        self.progress=ttk.Progressbar(root,style='lime.Horizontal.TProgressbar',maximum=100)
        self.place(self.progress,26,685,640,6)
        self.openbtn=self.button('播放成片',684,650,112,46,self.play,active=True)
        self.openbtn.configure(state='disabled')
        self.makebtn=self.button('生成彩笔 TV  →',806,650,246,46,self.generate,True,15)
        self.makebtn.configure(state='disabled')
        self.r.after(120,self.pump)
        songs=newest([MUSIC],AUDIO)
        if songs: self.setfile('music',BUTTERFLY if BUTTERFLY in songs else songs[0])
        items=recent()
        if source or items:
            self.r.after(160,lambda:self.analyse(Path(source) if source else items[0]))

    def u(self,n):
        return round(n*self.scale)
    def place(self,w,x,y,width,height):
        w.place(x=self.u(x),y=self.u(y),width=self.u(width),height=self.u(height))
        return w
    def frame(self,x,y,w,h,c):
        self.place(tk.Frame(self.r,bg=c,bd=0),x,y,w,h)
    def label(self,t,x,y,w,h,size=14,c=FG,b=False,bg=PANEL,a='w'):
        return self.place(tk.Label(self.r,text=t,font=(FONT,-self.u(size),'bold' if b else 'normal'),
                     fg=c,bg=bg,anchor=a,bd=0,padx=0,pady=0),x,y,w,h)
    def button(self,t,x,y,w,h,cmd,main=False,size=14,active=False):
        b=tk.Button(self.r,text=t,command=cmd,cursor='hand2',highlightthickness=0,relief='flat',
                    bd=0,fg=BG if main else FG,bg=LIME if main else EDGE,disabledforeground='#70777e',
                    activeforeground=BG if main else FG,activebackground='#d7ff8f' if main else '#404953',
                    font=(FONT,-self.u(size),'bold' if main else 'normal'))
        if not active:self.controls.append(b)
        return self.place(b,x,y,w,h)
    def entry(self,x,y,w,initial):
        box=tk.Entry(self.r,font=(FONT,-self.u(14)),fg=FG,bg=EDGE,relief='flat',
                     justify='center',insertbackground=LIME)
        box.insert(0,initial)
        box.bind('<KeyRelease>',self.update)
        self.controls.append(box)
        return self.place(box,x,y,w,36)
    def combo(self,x,y,w,items):
        box=ttk.Combobox(self.r,values=items,state='readonly',font=(FONT,-self.u(14)))
        self.controls.append(box)
        return self.place(box,x,y,w,36)
    def close(self):
        if self.busy:
            messagebox.showinfo('处理中','请等当前任务完成再关闭，避免中断录制或导出。')
        else:
            self.r.destroy()
    def play(self):
        if self.out and self.out.is_file(): os.startfile(self.out)
        else: os.startfile(OUTPUT)
    def showfile(self,k,path):
        self.paths[k]=path
        n=path.name if path else self.empty[k]
        if k=='photo' and path:n='已保存头像'
        limit={'photo':7,'intro':9}.get(k,25)
        self.files[k].configure(text=n if len(n)<=limit else n[:limit-2]+'…')
    def setfile(self,k,path):
        if k=='photo':
            if not self.player:
                messagebox.showinfo('玩家照片','请先载入比赛并选择主角。',parent=self.r)
                return
            if not path and not self.paths['photo']:return
            try:
                path=remember(self.player,path)
            except (OSError,ValueError,Image.DecompressionBombError) as exc:
                messagebox.showerror('未能保存头像',str(exc),parent=self.r)
                return
            if path:self.showfile('intro',None)
        elif k=='intro':
            # A complete screenshot overrides the card only for this player.
            # Removing the screenshot restores their saved portrait.
            self.showfile('photo',None if path or not self.player else portrait(self.player))
        elif k=='music':
            if path==BUTTERFLY or (self.paths['music']==BUTTERFLY and
                                  self.music_start.get()==BUTTERFLY_OFFSET):
                self.music_start.delete(0,'end')
                self.music_start.insert(0,BUTTERFLY_OFFSET if path==BUTTERFLY else '0')
        elif k=='folder' and path:self.redo.set(False)
        self.showfile(k,path)
        self.update()
    def clear(self,k):
        self.setfile(k,None)
    def select(self,k):
        if k=='folder':
            name=filedialog.askdirectory(parent=self.r,title='每次阵亡一条视频，按文件名中的数字升序排列')
        else:
            ext=AUDIO if k=='music' else IMAGES
            name=filedialog.askopenfilename(parent=self.r,title='本地配乐' if k=='music' else self.empty[k],
                initialdir=str(MUSIC if k=='music' else Path.home()/'Pictures'),
                filetypes=[('可用素材',' '.join('*'+e for e in sorted(ext)))])
        if name:self.setfile(k,Path(name))
    def browse(self):
        choices=recent()
        name=filedialog.askopenfilename(parent=self.r,title='选择单场 5E 比赛',
                initialdir=str(choices[0].parent if choices else ROOT),
                filetypes=[('5E 比赛','*.zip *.dem')])
        if name:self.analyse(Path(name))
    def more(self):
        from tkinter.simpledialog import askfloat
        if self.paths['folder']:
            tail=askfloat('导入片段','每个片段在阵亡后还保留了多少秒？',initialvalue=float(self.tail),minvalue=.01,maxvalue=30,parent=self.r)
            if tail is not None:self.tail=str(tail)
        shift=askfloat('卡点微调','截取区间偏移（秒）\n正数让画面晚一点开始，负数保留更多前摇。',initialvalue=float(self.shift),minvalue=-1,maxvalue=1,parent=self.r)
        if shift is not None:self.shift=str(shift)
    def analyse(self,source):
        self.start(lambda cb:(source,load(source)),self.loaded,'正在读取比赛和玩家信息…')
    def loaded(self,result):
        source,self.project=result
        self.player=None
        self.source_label.configure(text=source.name)
        self.paths['folder']=None
        self.files['folder'].configure(text=self.empty['folder'])
        self.redo.set(False)
        data,_,work=self.project
        self.ps=players(data)
        self.roster['values']=[f"{p['name']}     ·     {p['k']} K  /  {p['d']} D" for p in self.ps]
        pick=min(range(len(self.ps)),key=lambda i:(not bool(cached(work,self.ps[i])),self.ps[i]['k']/max(1,self.ps[i]['d'])))
        self.roster.current(pick)
        self.update()
        from .inputs import slug
        recent_outputs=[f for f in OUTPUT.glob("*.mp4") if f.name.startswith("彩笔TV-"+slug(self.ps[pick]['name'])+"-") and f.with_suffix(".json").exists()]
        self.out=max(recent_outputs,key=lambda q:q.stat().st_mtime,default=None)
        self.openbtn.configure(state="normal" if self.out else "disabled")
    def params(self):
        return dict(bpm=float(self.bpm.get()),beats=int(self.beats.get()),game=self.volume.get()/100,
                    music_start=float(self.music_start.get()),tail=float(self.tail),shift=float(self.shift),
                    refresh=self.redo.get(),**self.paths)
    def update(self,*_):
        if self.busy or not self.project or self.roster.current()<0:return
        data,_,work=self.project
        p=self.ps[self.roster.current()]
        if self.player is not p:
            self.player=p
            self.showfile('intro',None)
            self.showfile('photo',portrait(p))
        self.makebtn.configure(state='disabled')
        try:
            opts=self.params()
            if not 0<=opts['music_start']<=3600:raise ValueError('音乐起点应在 0 到 3600 秒之间。')
            if opts['intro']:
                with Image.open(opts['intro']) as src:
                    image=ImageOps.pad(src.convert('RGB'),(1280,720))
            else:
                image=slate(data,p,opts['photo'])
            self.photo=ImageTk.PhotoImage(image.resize((self.u(600),self.u(337)),Image.Resampling.LANCZOS))
            self.preview.configure(image=self.photo,text='')
            self.mapline.configure(text=f"片头预览    /    {data['map'].upper()}    /    {p['name']}")
            plan=timeline(p['deaths'],opts['bpm'],opts['beats'])
            dur=plan[-1]['end']/30
            self.strip.delete('all')
            n=len(plan)+1
            for i,label in enumerate(['片头']+[str(ev['round']).zfill(2) for ev in plan]):
                x=600*i/n
                self.strip.create_rectangle(self.u(x),self.u(4),self.u(x+600/n-3),self.u(34),fill=ACC if not i else '#2b3d39',outline='')
                if n<=26 or i%2==0:
                    self.strip.create_text(self.u(x+300/n-1),self.u(19),text=label,fill=BG if not i else '#caf2dd',font=(FONT,-self.u(11),'bold'))
            self.stats.configure(text=f"阵亡回合    ·    {len(plan)} 段    /    预计 {dur:.1f} 秒    /    720p   30 fps")
            imported=bool(opts['folder'])
            hit=bool(cached(work,p)) and not opts['refresh']
            badge='外部片段' if imported else '●  录像已缓存' if hit else '需启动 CS2'
            self.cache_label.configure(text=badge)
            if not hit and not imported and not find_csdm(): raise ValueError('未找到 CS Demo Manager，请先安装或导入已录视频。')
            self.status.configure(text='已选择本地素材，生成时无需启动游戏。' if hit or imported else '保持 Steam 已登录、游戏关闭。录制期间 CS2 会打开，结束后自动退出。')
            self.makebtn.configure(state='normal',text='生成彩笔 TV  →' if hit or imported else '录制并生成  →')
            self.progress['value']=0
        except Exception as exc:
            self.status.configure(text=str(exc) if not isinstance(exc,ValueError) or 'convert' not in str(exc) else '请填写有效的速度和音乐起点。')
    def generate(self):
        opts=self.params()
        pr,p=self.project,self.player
        self.start(lambda cb:produce(pr,p,cb,**opts),self.ready,'正在准备片段…')
    def ready(self,path):
        self.out=path
        self.redo.set(False)
        self.update()
        self.openbtn.configure(state='normal')
        self.status.configure(text='已导出    '+path.name)
        self.progress['value']=100
    def start(self,func,on_success,text):
        if self.busy:return
        self.busy=True
        self.callback=on_success
        self.status.configure(text=text)
        for control in self.controls:control.configure(state='disabled')
        self.progress.configure(mode='indeterminate')
        self.progress.start(18)
        def work():
            try:
                data=func(lambda s:self.events.put(('progress',s)))
                self.events.put(('done',data))
            except Exception as exc:
                import traceback
                (WORK/'last-error.log').write_text(traceback.format_exc(),encoding='utf-8')
                self.events.put(('error',str(exc)))
        threading.Thread(target=work,daemon=False).start()
    def pump(self):
        try:
            while not self.events.empty():
                kind,payload=self.events.get_nowait()
                if kind=='progress':
                    self.status.configure(text=payload)
                    if payload.endswith('%'):
                        self.progress.stop()
                        self.progress.configure(mode='determinate',value=int(payload.split(' ')[-1][:-1]))
                    continue
                self.busy=False
                self.progress.stop()
                self.progress.configure(mode='determinate',value=0)
                for control in self.controls:
                    control.configure(state='readonly' if isinstance(control,ttk.Combobox) else 'normal')
                if kind=='done':
                    self.callback(payload)
                else:
                    if not self.project:self.makebtn.configure(state='disabled')
                    self.status.configure(text='任务未完成，详情见 work / last-error.log')
                    messagebox.showerror('未能完成',payload[:900],parent=self.r)
        finally:self.r.after(120,self.pump)

def launch(source=None):
    r=tk.Tk()
    Studio(r,source)
    r.mainloop()
