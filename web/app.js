'use strict';
const $=id=>document.getElementById(id);
const icons={
  folder:'M2 7V5a1 1 0 011-1h6l3 3h8a2 2 0 012 2v9a2 2 0 01-2 2H4a2 2 0 01-2-2V7M2 10h20',
  power:'M12 2v10M6.5 5a9 9 0 1011 0',
  upload:'M12 16V3m-5 5 5-5 5 5M4 15v4a2 2 0 002 2h12a2 2 0 002-2v-4',
  refresh:'M21 11a9 9 0 00-16-5l-2 3m0-6v6h6M3 13a9 9 0 0016 5l2-3m0 6v-6h-6',
  back:'M20 12H4m7-7-7 7 7 7',right:'M9 5l7 7-7 7',
  expand:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
  board:'M3 4h18v16H3zM3 9h18M3 14h18M10 9v11M16 9v11',
  person:'M16 8a4 4 0 11-8 0 4 4 0 118 0M4 21v-1a6 6 0 016-6h4a6 6 0 016 6v1',
  close:'M6 6l12 12m0-12L6 18',music:'M9 18V5l12-2v13M9 18a3 3 0 11-6 0 3 3 0 016 0m12-2a3 3 0 11-6 0 3 3 0 016 0',
  plus:'M12 4v16M4 12h16',sliders:'M4 7h4m4 0h8M4 17h9m4 0h3M8 4v6h4V4zm5 10v6h4v-6z',
  image:'M3 4h18v16H3zM3 18l5-5 3 3 4-5 6 6M10 9a1.5 1.5 0 11-3 0 1.5 1.5 0 013 0',play:'M6 3l15 9-15 9z'
};
function svg(key){
  const ns='http://www.w3.org/2000/svg',s=document.createElementNS(ns,'svg'),p=document.createElementNS(ns,'path');
  for(const [k,v] of Object.entries({width:18,height:18,viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':1.8,'stroke-linejoin':'round','stroke-linecap':'round','aria-hidden':'true'}))s.setAttribute(k,v);
  p.setAttribute('d',icons[key]);s.append(p);return s;
}
function button(id,txt,icon){$(id).replaceChildren(svg(icon),txt)}
document.querySelectorAll('[data-icon]').forEach(el=>el.prepend(svg(el.dataset.icon)));
function el(tag,txt,cls){const a=document.createElement(tag);if(txt!=null)a.textContent=txt;if(cls)a.className=cls;return a}
const maps={de_mirage:'荒漠迷城',de_nuke:'核子危机',de_inferno:'炼狱小镇',de_dust2:'炙热沙城 II',de_train:'列车停放站',de_ancient:'远古遗迹',de_anubis:'阿努比斯',de_overpass:'死亡游乐园',de_vertigo:'殒命大厦',de_cache:'死城之谜',cs_office:'办公室'};
const mapName=m=>maps[m]||m?.split('_').slice(1).join(' ').toUpperCase()||'CS2 比赛';
const png=s=>'data:image/png;base64,'+s;
const art=m=>'url("/api/map?id='+encodeURIComponent(m)+'")';
let state,selected='',mode='auto',locked=false,timer,draft=false,home=true;
const players=()=>state.match.teams.flatMap(t=>t.players);
const current=()=>players().find(p=>p.id===selected);
const context=()=>({version:state.version,player:selected,avatar:mode});
function notify(msg,bad=false){
  const n=$('notice');n.textContent=msg;n.className=bad?'err':'';
  if(!n.matches(':popover-open'))n.showPopover();
  clearTimeout(timer);timer=setTimeout(()=>n.hidePopover(),bad?6500:3300);
}
function busy(text,percent=0){
  locked=!!text;$('busy').hidden=!locked;$('task').textContent=text||'';
  const b=$('busy').querySelector('progress');if(percent)b.value=percent;else b.removeAttribute('value');
  document.querySelector('main').inert=locked;document.querySelector('header').inert=locked;
}
async function api(url,body){
  const config=body===undefined?{}:{method:'POST',headers:{'X-CaiBiTV':'1'},body:body instanceof Blob?body:JSON.stringify(body)};
  let res;try{res=await fetch('/api/'+url,config)}catch{throw Error('连接已断开，请重新运行「启动网页版.cmd」。')}
  const data=await res.json();if(!res.ok)throw Error(data.error||'操作失败，请重试。');return data;
}
async function run(text,fn){
  if(locked)return;
  busy(text);
  try{await fn()}catch(e){notify(e.message,true)}finally{busy('')}
}
function renderStart(){
  home=true;selected='';$('movie').pause();$('edit').hidden=true;$('start').hidden=false;
  const r=$('recent');r.replaceChildren();
  const map=state.recent.find(x=>x.art)?.map||state.backdrop;
  if(map)$('hero').style.setProperty('--art',art(map));
  else $('hero').style.removeProperty('--art');
  for(const item of state.recent){
    const b=el('button',null,'recent'),thumb=el('span',null,'thumb'),desc=el('span');
    if(item.art)thumb.style.backgroundImage=art(item.map);
    else thumb.classList.add('empty-map');
    if(!item.art)thumb.append(svg('play'),item.name.split('.').pop().toUpperCase());
    desc.append(el('strong',mapName(item.map)),el('small',item.name));
    b.append(thumb,desc,el('small',item.size+' MB'),el('small',item.date),svg('right'));
    b.title=item.name;b.onclick=()=>run('解析比赛与玩家名单…',async()=>openMatch(await api('choose',{id:item.id})));
    r.append(b);
  }
  if(!state.recent.length)r.append(el('div','暂未发现 5E 本地比赛，可直接拖入录像。','empty'));
}
function setTrack(){
  $('offset').value=state.music.find(s=>s.id===$('track').value)?.start||0;
}
function fillMusic(id){
  $('track').replaceChildren(...state.music.map(s=>new Option(s.name,s.id)),new Option('原创电摇 · 下班打卡',''));
  if(id!==undefined)$('track').value=id;setTrack();
}
function openMatch(data){
  state=data;selected='';home=false;mode='auto';$('redo').checked=false;
  $('start').hidden=true;$('edit').hidden=false;$('result').hidden=true;
  $('fileName').textContent=data.match.name;$('mapTitle').textContent=mapName(data.match.map);
  fillMusic();refresh();scrollTo(0,0);
}
function choose(id){
  selected=id;mode=current().photo?'custom':'auto';$('redo').checked=false;
  $('result').hidden=true;refresh();
  document.querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
}
function refresh(){
  const m=state.match,p=current(),official=!!(m.board||m.manual);
  $('source').textContent=m.board?'5E 计分板':m.manual?'5E 手填数据':'Demo 统计';
  const roster=$('players');roster.replaceChildren();
  for(const [idx,t] of m.teams.entries()){
    const team=el('div',null,'team'+(idx?' b':'')),title=el('strong',idx?'TEAM-B':'TEAM-A');
    title.append(el('b',t.score));team.append(title,el('span','杀 / 助 / 死'),el('span',official?'Rating+':'K/D'));roster.append(team);
    for(const row of t.players){
      const b=el('button',null,'player'+(idx?' b':'')),on=row.id===selected;
      const pic=(on&&mode==='auto'?null:row.photo)||row.icon;
      const img=el(pic?'img':'span',pic?null:row.name.slice(0,1).toUpperCase(),'avatar');
      if(pic){img.src=png(pic);img.alt=''}
      b.setAttribute('aria-pressed',String(on));b.title=row.name+' · '+row.id;
      const [k,,d]=row.kad;
      b.append(img,el('span',row.name,'nick'),el('span',row.kad.join(' / ')),el('b',official?row.rating.toFixed(2):d?(k/d).toFixed(2):'—'));
      b.onclick=()=>choose(row.id);roster.append(b);
    }
  }
  $('active').textContent=p?p.name:'请从名单中选择一位玩家';
  $('save').disabled=$('photoBtn').disabled=!p;
  $('boardInfo').textContent=m.board?'已匹配 10 人':m.manual?'本场手填数据':'粘贴或拖入全场截图';
  $('correct').hidden=!m.board;$('reset').hidden=!official;
  button('boardBtn',official?'更换计分板':'导入 5E 计分板','board');
  $('photoInfo').textContent=!p?'选人后可换头像':mode==='custom'?'自定义图片':p.icon?'来自计分板':'昵称首字';
  $('toggle').hidden=!p?.photo;$('toggle').textContent=mode==='custom'?(p?.icon?'用截图头像':'用昵称'):'用自定义';
  $('movie').hidden=true;$('movie').pause();$('cover').hidden=false;$('expand').hidden=false;
  const img=$('cover');img.className='wait';$('expand').disabled=true;
  img.onload=()=>{img.className='';$('expand').disabled=false};
  img.onerror=()=>{img.className='';notify('预览加载失败，请重新载入比赛。',true)};
  img.src='/api/preview?'+new URLSearchParams(context());update();
}
function update(){
  const p=current(),r=p?.rounds||[],hz=+$('bpm').value,beats=+$('beats').value;
  const reuse=p?.cached&&!$('redo').checked,h=+$('height').value;
  $('redoBox').hidden=!p?.cached;
  $('length').textContent=r.length&&hz>=80&&hz<=195?r.length+' 段 · '+((8+r.length*beats)*60/hz).toFixed(1)+' 秒 · 30 fps':'';
  $('strip').replaceChildren(...['片头',...r.map(i=>'R'+i)].map(t=>el('span',t)));
  $('strip').hidden=!r.length;$('gain').textContent=$('volume').value+'%';
  $('render').disabled=!r.length||hz<80||hz>195;
  button('render',reuse||!p?'生成视频':'录制并生成','play');
  $('explain').textContent=!p?'请选择本场玩家，选中后可导出封面或视频。':!r.length?'本场没有阵亡记录，可以导出战绩图。':reuse?
    '复用 '+(p.height?p.height+'p ':'')+'录像，无需启动 CS2。'+(p.height&&h>p.height?'输出将放大，提升细节请勾选重新录制。':''):
    '生成时将打开 CS2，以 '+h+'p 录制 '+r.length+' 段。';
}
function review(sheet,isDraft){
  draft=isDraft;
  $('issues').textContent=[...(sheet.warnings||[]),sheet.rows.some(r=>r.weak?.length)?'橙色单元格需要核对。':'请对照截图昵称检查对应玩家及数值。'].join(' ');
  $('cells').replaceChildren();
  for(const r of sheet.rows){
    const tr=el('tr'),a=el('td'),b=el('td'),avatar=el('img'),name=el('img'),select=el('select');
    avatar.src=png(r.icon);name.src=png(r.tag);a.append(avatar,name);
    for(const p of players()){
      const label=players().filter(v=>v.name===p.name).length>1?p.name+' · '+p.id.slice(-6):p.name;
      select.add(new Option(label,p.id));
    }
    select.value=r.id;b.append(select);tr.append(a,b);
    r.stats.forEach((v,i)=>{
      const box=el('input'),td=el('td');box.value=v??'';box.required=true;box.inputMode='decimal';
      if(r.weak?.includes(i))box.className='weak';
      td.append(box);tr.append(td);
    });
    $('cells').append(tr);
  }
  $('review').showModal();
}
$('sheet').onsubmit=async e=>{
  e.preventDefault();const submit=e.submitter;submit.disabled=true;
  try{
    const rows=Array.from($('cells').rows,tr=>({id:tr.querySelector('select').value,stats:Array.from(tr.querySelectorAll('input'),x=>x.value.trim()?Number(x.value):null)}));
    state=await api('apply',{...context(),draft,rows});$('review').close();$('result').hidden=true;refresh();notify('已保存本场战绩和头像。');
  }catch(e){notify(e.message,true)}finally{submit.disabled=false}
};
function upload(kind,file){
  if(!file||locked)return;
  if(kind!=='demo'&&home)return notify('请先导入对应的 Demo。',true);
  if(kind==='photo'&&!selected)return notify('请先选主角。',true);
  run({demo:'解析选手名单与回合…',board:'正在识别十人战绩和头像…',music:'正在添加配乐…',photo:'正在更新头像…'}[kind],async()=>{
    const q=new URLSearchParams({...context(),kind,name:file.name||'clipboard.png'});
    const data=await api('upload?'+q,file);
    if(kind==='demo')return openMatch(data);
    if(data.draft){state.version=data.version;review(data.draft,true);return}
    state=data;$('result').hidden=true;
    if(kind==='photo')mode='custom';
    if(kind==='board'){mode='auto';notify('已为本场 10 名玩家匹配战绩和头像。')}
    if(kind==='music')fillMusic(data.track);
    refresh();
  });
}
for(const b of document.querySelectorAll('[data-file]')){
  const kind=b.dataset.file,input=$(kind+'File');b.onclick=()=>input.click();
  input.onchange=()=>{upload(kind,input.files[0]);input.value=''};
}
function fileKind(file,target){
  if(/\.(dem|zip)$/i.test(file.name))return 'demo';
  if(/\.(mp3|wav|flac|m4a|ogg|aac|opus)$/i.test(file.name))return 'music';
  return target.closest('[data-kind]')?.dataset.kind==='photo'?'photo':'board';
}
document.addEventListener('paste',e=>{
  if(home||document.querySelector('dialog[open]'))return;
  const file=e.clipboardData.files[0];if(file&&file.type.startsWith('image/'))upload('board',file);
});
window.addEventListener('dragover',e=>{
  e.preventDefault();if(locked||document.querySelector('dialog[open]'))return;
  $('drop').hidden=false;
  $('drop').textContent=e.target.closest('[data-kind="photo"]')?'松开以更换头像':'松开以导入文件';
});
window.addEventListener('dragleave',e=>{if(!e.relatedTarget)$('drop').hidden=true});
window.addEventListener('drop',e=>{
  e.preventDefault();$('drop').hidden=true;if(document.querySelector('dialog[open]'))return;
  const f=e.dataTransfer.files[0];if(f)upload(fileKind(f,e.target),f);
});
function ask(title,text,label,fn){
  $('ask').querySelector('h2').textContent=title;$('ask').querySelector('p').textContent=text;
  $('confirm').textContent=label;$('confirm').onclick=()=>{$('ask').close();fn()};$('ask').showModal();
}
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('correct').onclick=()=>review(state.match.board,false);
$('toggle').onclick=()=>{mode=mode==='auto'?'custom':'auto';$('result').hidden=true;refresh()};
$('reset').onclick=()=>ask('恢复 Demo 战绩？','本场将不再使用计分板的头像与数据，原始截图不会被删除。','恢复',()=>run('恢复战绩…',async()=>{
  state=await api('reset',context());$('result').hidden=true;refresh();
}));
$('bpm').oninput=$('volume').oninput=$('beats').onchange=$('redo').onchange=$('height').onchange=update;
$('track').onchange=setTrack;$('tune').onclick=()=>{$('advanced').hidden=!$('advanced').hidden};
function zoom(url){$('zoom').querySelector('img').src=url;$('zoom').showModal()}
$('expand').onclick=$('cover').onclick=()=>zoom($('cover').src);
$('zoom').onclick=()=>$('zoom').close();
function result(file,video){
  $('result').hidden=false;
  $('result').querySelector('span').textContent='已存到成片目录 · '+file.name;
  $('download').href=file.url;$('download').download=file.name;
  const show=()=>{
    if(!video){zoom(file.url);return}
    const movie=$('movie');
    movie.hidden=false;$('expand').hidden=true;$('cover').hidden=true;movie.src=file.url;
    $('view').textContent='返回封面';$('view').onclick=()=>{refresh();$('view').textContent='播放成片';$('view').onclick=show};
    movie.scrollIntoView({block:'nearest'});
  };
  $('view').onclick=show;$('view').textContent='查看';
  if(video)show();else notify('战绩图已保存到成片目录。');
}
$('save').onclick=()=>run('导出战绩图…',async()=>result(await api('cover',context()),false));
async function watch(job){
  while(job.status==='running'){
    busy(job.text,job.percent);await new Promise(r=>setTimeout(r,850));job=await api('job');
  }
  if(job.status==='error')throw Error(job.text);
  state=await api('state');$('redo').checked=false;refresh();result(job.video,true);
}
$('render').onclick=()=>{
  const p=current(),record=!p.cached||$('redo').checked;
  if(!$('offset').checkValidity()||!$('offset').value){
    $('advanced').hidden=false;$('offset').focus();return notify('请输入 0 到 3600 秒的音乐起点。',true);
  }
  const make=()=>run('准备素材…',async()=>watch(await api('render',{...context(),track:$('track').value,
    height:+$('height').value,refresh:$('redo').checked,allow_record:record,bpm:+$('bpm').value,
    beats:+$('beats').value,volume:+$('volume').value,offset:+$('offset').value})));
  if(!record)return make();
  ask('启动 CS2 录制？','即将录制 '+p.name+' 的 '+p.rounds.length+' 段 '+$('height').value+'p 回放。请先登录 Steam 并关闭游戏，录制时请勿操作回放，录完会自动退出。','开始录制',make);
};
$('folder').onclick=()=>api('folder',{}).catch(e=>notify(e.message,true));
$('quit').onclick=()=>ask('关闭本地服务？','项目文件和导出的成片会保留在电脑上。','关闭服务',()=>run('正在退出…',async()=>{
  await api('quit',{});$('movie').pause();$('start').hidden=$('edit').hidden=document.querySelector('header').hidden=true;$('stopped').hidden=false;
}));
function start(){
  run('读取本机比赛…',async()=>{
    state=await api('state');
    if(state.job.status==='running'){
      openMatch(state);choose(state.job.player);await watch(state.job);
    }else renderStart();
  });
}
$('reload').onclick=$('home').onclick=$('back').onclick=start;
start();
