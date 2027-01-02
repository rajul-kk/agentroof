"""The dashboard's page and icon."""

ICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<rect width="512" height="512" rx="112" fill="#17211f"/>
<path d="M346 150A142 142 0 1 0 398 256" fill="none" stroke="#e6eee9" stroke-width="44" stroke-linecap="round"/>
<circle cx="398" cy="256" r="40" fill="#f4b63f"/>
</svg>"""

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>agentroof</title>
<link rel="icon" href="/icon.svg">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="devloop-token" content="__TOKEN__">
<style>
:root{
  color-scheme:light dark;
  --bg:light-dark(#e8eeea,#17211f);--panel:light-dark(#f7faf8,#1e2a27);--line:light-dark(#cad5ce,#31413c);
  --ink:light-dark(#16211d,#e6eee9);--dim:light-dark(#52635b,#9bb0a8);
  --work:light-dark(#935600,#f4b63f);--go:light-dark(#0d704d,#5bd1a1);--stop:light-dark(#b93423,#ff8672);
  --done:light-dark(#9fb4a9,#48605a);
  --body:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;
  --sign:Bahnschrift,"DIN Alternate","Roboto Condensed",var(--body);
  --mono:"Cascadia Mono",Consolas,ui-monospace,Menlo,monospace;
}
*{box-sizing:border-box}
html{background:var(--bg)}
body{margin:0;font:14px/1.5 var(--body);color:var(--ink);overflow-wrap:anywhere}
button,input{font:inherit;color:inherit}
button{background:none;border:0;padding:0;text-align:left;cursor:pointer}
:focus-visible{outline:2px solid var(--work);outline-offset:2px;border-radius:4px}
#app{display:grid;grid-template-columns:216px minmax(0,1fr);min-height:100vh}
#rail{border-right:1px solid var(--line);padding:22px 12px;display:flex;flex-direction:column;gap:2px;position:sticky;top:0;height:100vh;overflow:auto}
.brand{display:flex;align-items:center;gap:9px;font:600 18px/1 var(--sign);padding:0 10px 18px}
.brand svg{width:22px;height:22px}
#rail a{display:flex;align-items:center;gap:8px;padding:7px 10px;border-radius:7px;color:var(--dim);text-decoration:none}
#rail a:hover{color:var(--ink)}
#rail a[aria-current]{background:var(--panel);color:var(--ink);font-weight:600}
#rail a span:first-child{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#rail hr{border:0;border-top:1px solid var(--line);margin:8px 10px;width:auto;align-self:stretch}
.n{font:600 13px/1 var(--sign);font-variant-numeric:tabular-nums}
.you{color:var(--stop)}.running,.review{color:var(--work)}.ready{color:var(--go)}.dim{color:var(--dim)}
#foot{margin-top:auto;padding:12px 10px 0;font-size:12px;color:var(--dim);display:flex;gap:12px;flex-wrap:wrap}
#foot button,.link{color:var(--ink);text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px}
#foot button:hover,.link:hover{text-decoration-color:currentColor}
main{padding:30px 36px 60px;max-width:940px;width:100%}
h1{font:600 30px/1.15 var(--sign);margin:0;letter-spacing:-.01em;text-wrap:balance}
h2{font:600 17px/1.3 var(--sign);margin:34px 0 8px}
h3{font:600 14px/1.4 var(--body);margin:16px 0 4px}
p{margin:6px 0 0;max-width:72ch}
.lede{color:var(--dim);margin-top:8px}
.lede+.rows{margin-top:16px}
.rows{border-top:1px solid var(--line)}
.row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 18px;padding:11px 0;border-bottom:1px solid var(--line);align-items:baseline}
.row>.full{grid-column:1/-1}
.row.sub{margin-left:18px;padding-left:16px;border-left:2px solid var(--line)}
.id{font-weight:600}
.where{color:var(--dim);font-size:13px;font-weight:400}.where.you{color:var(--stop)}
.id+.where,:is(.sum,summary)>span:nth-child(2)>span.where{margin-left:8px}
.ask{font-weight:600}.ask+.where{display:block;margin:0!important}
.clip{display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical;overflow:hidden;color:var(--dim)}
.act{border:1px solid var(--line);border-radius:6px;padding:3px 10px;font-size:13px;background:var(--panel);white-space:nowrap}
.act:hover{border-color:var(--dim)}
.act[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:var(--bg)}
.picks{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:8px 0}.picks>span{margin-right:4px}
fieldset{border:0;margin:0;padding:0;min-width:0}fieldset:disabled{opacity:.6}
.pick{display:flex;gap:10px;align-items:baseline;padding:4px 0}
pre{font:12.5px/1.5 var(--mono);background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px 12px;margin:10px 0;overflow-x:auto}
.track{display:flex;gap:2px;height:10px;margin:8px 0 6px;border-radius:4px;overflow:hidden}
.track i{flex:1 1 0;min-width:6px;background:var(--line)}
.track .s-done,.key i.done{background:var(--go)}.track .s-running,.key i.running{background:var(--work)}
.key i.rest{background:var(--line)}.track+.key{flex-wrap:wrap;gap:2px 16px;margin:0}
.proj{display:grid;grid-template-columns:minmax(0,210px) minmax(0,1fr) 190px;gap:4px 18px;align-items:center;padding:11px 0;border-bottom:1px solid var(--line);color:inherit;text-decoration:none}
.proj:hover .id{text-decoration:underline;text-underline-offset:3px}
.proj .id{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.proj .track{height:8px;margin:0}
.goal{border-bottom:1px solid var(--line)}.goal.sub{margin-left:18px}.goal .proj{border:0;padding:2px 0 10px}.goal .task:last-of-type{border:0}
.aim>summary{padding-top:10px}.aim>summary .clip{color:var(--ink)}.aim[open]>summary .clip{display:block}.aim>div{padding:0 0 10px 18px}
.row .proj{border:0;padding:4px 0 0}
.more{display:block;padding:10px 0;color:var(--dim)}.more:hover{color:var(--ink)}
.sum>.where:last-child,summary>.where:nth-child(3){max-width:36ch;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tabs{display:flex;gap:20px;margin:22px 0 0;border-bottom:1px solid var(--line);overflow-x:auto;scrollbar-width:none}
.tabs button{padding:7px 0;color:var(--dim);border-bottom:2px solid transparent;margin-bottom:-1px;white-space:nowrap}
.tabs button[aria-selected=true]{color:var(--ink);border-color:var(--ink);font-weight:600}
#q{width:100%;margin:18px 0 4px;padding:8px 12px;border:1px solid var(--line);border-radius:7px;background:var(--panel)}
#q::placeholder{color:var(--dim)}
details>summary{cursor:pointer;list-style:none}
details>summary::-webkit-details-marker{display:none}
.group>summary{font:600 15px/1.3 var(--sign);margin:20px 0 0;padding:7px 10px;border-radius:6px;background:var(--panel);display:flex;gap:9px;align-items:center}
.group>summary .mark{flex:none}.group .rows{border-top:0}
.group>summary::after{content:"show";font:13px var(--body);color:var(--dim);margin-left:auto}
.group[open]>summary::after{content:"hide"}
.task{border-bottom:1px solid var(--line)}
.task>summary,.task>.sum{padding:9px 10px;display:grid;grid-template-columns:12px minmax(0,1fr) auto;gap:2px 10px;align-items:baseline}
.line{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.line .id{margin-right:9px}.task[open] .line{white-space:normal}
.chips{display:flex;gap:6px;align-items:baseline;justify-content:flex-end;font-size:12.5px;color:var(--dim)}
.chip{border:1px solid var(--line);border-radius:5px;padding:0 7px;white-space:nowrap;max-width:24ch;overflow:hidden;text-overflow:ellipsis;color:inherit;text-decoration:none}
a.chip:hover{color:var(--ink);border-color:var(--dim)}
.task>summary:hover .id{text-decoration:underline;text-underline-offset:3px}
.task .clip{grid-column:2/-1}
.task[open] .clip{display:none}
.mark{width:9px;height:9px;border-radius:2px;background:var(--done)}
.mark.running{background:var(--work)}.mark.review{background:none;border:2px solid var(--work)}.mark.you{background:var(--stop)}.mark.ready{background:none;border:2px solid var(--go)}
.mark.waiting,.mark.later{background:none;border:1px dashed var(--dim)}.mark.dropped{background:none;border:1px solid var(--line)}
.body{padding:0 10px 14px 32px}
dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:4px 18px;margin:10px 0 0}
dt{color:var(--dim)}dd{margin:0}
.kv{margin:0}.kv dt,.kv dd{padding:6px 0;border-bottom:1px solid var(--line)}.kv{gap:0}.kv dt{padding-right:24px}
.gauge{height:6px;border-radius:3px;background:var(--line);margin-top:6px;max-width:340px;overflow:hidden}
.gauge i{display:block;height:100%;background:var(--ink)}
.gauge.hot i{background:var(--stop)}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:0 44px}
.md{max-width:80ch}.md ul{margin:4px 0;padding-left:20px}.md li{margin:3px 0}
code{font:12.5px/1.5 var(--mono);background:var(--panel);padding:1px 4px;border-radius:4px}
#alert{background:var(--stop);color:var(--bg);padding:9px 36px;font-weight:600}
#alert:empty{display:none}
.lane .after{grid-column:2/-1}.fix{display:flex;gap:16px;justify-content:space-between;align-items:center}
.skel{height:14px;border-radius:4px;background:var(--line);margin:14px 0}
.answer{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:6px}
__GRAPH__
.scroll{overflow-x:auto;margin-top:12px}
.answer input{flex:1 1 260px;padding:5px 10px;border:1px solid var(--line);border-radius:6px;background:var(--panel)}
.lane{display:grid;grid-template-columns:minmax(80px,170px) minmax(0,1fr) minmax(110px,auto);gap:12px;align-items:center;padding:6px 0;border-bottom:1px solid var(--line)}
.lane.use{grid-template-columns:200px minmax(0,1fr) 230px}.lane .gauge{margin:0;max-width:none}
.lane>span:first-child{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lane.axis{border:0;padding:0;color:var(--dim);font-size:12px}.lane.axis div{display:flex;justify-content:space-between}
.bar{position:relative;height:12px;background:linear-gradient(90deg,var(--line) 1px,transparent 1px) 0 0/25% 100%}
.bar i{position:absolute;top:2px;height:8px;border-radius:2px;background:var(--done)}
.bar i.running{background:var(--work)}.bar i.ok{background:var(--go)}.bar i.failed,.bar i.overdue{background:var(--stop)}
.bar b{position:absolute;top:-2px;bottom:-2px;border-left:2px dotted var(--ink)}
.weeks{display:flex;gap:10px;align-items:flex-end;height:72px;margin:14px 0 4px;max-width:560px}
.weeks div{flex:1;display:flex;gap:1px;align-items:flex-end;height:100%}
.weeks i{flex:1;background:var(--done);min-height:1px}.weeks i.r{background:var(--stop)}.weeks i.l{background:var(--go)}
.key{display:flex;gap:16px;font-size:12px;color:var(--dim);margin-bottom:6px}.key i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px;background:var(--done)}
.key i.r{background:var(--stop)}.key i.l{background:var(--go)}
@media(max-width:600px){.thread>.sum>.where{grid-column:2/-1;max-width:none!important}.task>summary .chips{grid-column:2/-1;justify-content:flex-start;flex-wrap:wrap}.lane.use{grid-template-columns:minmax(0,1fr) auto}.lane.use .gauge{grid-column:1/-1;order:1}.proj{grid-template-columns:minmax(0,1fr) auto}.proj .track{grid-column:1/-1;order:1}.sum>.where:last-child,summary>.where:nth-child(3){max-width:16ch}.lane{grid-template-columns:minmax(0,1fr) auto;row-gap:6px}.lane .bar,.lane.axis div{grid-column:1/-1;order:1}.lane.axis>span{display:none}}
@media(max-width:860px){
  #app{display:block}
  #rail{position:static;height:auto;flex-direction:row;align-items:center;border:0;border-bottom:1px solid var(--line);padding:10px 14px;overflow-x:auto;scrollbar-width:none}
  #rail a{flex:none}.brand{padding:0 6px 0 0}.brand b{display:none}
  #rail hr{display:none}
  #foot{margin:0 0 0 auto;padding:0 0 0 10px;flex-wrap:nowrap;white-space:nowrap}
  main{padding:20px 18px 36px}#alert{padding:9px 18px}
  h1{font-size:24px}
}
.embed,.embed body{background:none}
.embed #app{min-height:0}.embed main{padding:16px 10px 8px;max-width:none}.embed #rail{padding:2px 10px 8px}
.embed h1{font-size:21px}
.embed .brand b{display:none}
@media(min-width:861px){.embed #rail{padding:16px 12px}.embed main{padding:24px 40px 32px}}
</style>
</head>
<body>
<div id="alert" role="status"></div>
<div id="app">
<nav id="rail" aria-label="Views"></nav>
<main id="main"><div class="skel" style="width:46%;height:28px"></div><div class="skel" style="width:70%"></div><div class="skel"></div><div class="skel"></div></main>
</div>
<script type="application/json" id="boot">__SNAPSHOT__</script>
<script>
'use strict';
const $=id=>document.getElementById(id);
const EMBED=window.parent!==window;
const TOKEN=document.querySelector('meta[name=devloop-token]').content;
const NAMES={you:'Waiting on you',review:'In review',running:'In progress',ready:'To do',later:'Put off by you',waiting:'Waiting on other tasks',done:'Done',dropped:'Dropped'};
const ui={open:new Set(),shut:new Set(),q:'',tab:'tasks',note:'handoff',at:'#/',drafts:{},more:{}};
const trails={},graphs={},readiness={};
let data=null,tag='',notes={},seen='',timer=0,hostModes=[],hostMode='inline';

function h(name,props,...kids){
  const [t,...cls]=name.split('.'),n=document.createElement(t||'div');
  if(cls.length)n.className=cls.join(' ');
  for(const [k,v] of Object.entries(props||{})){
    if(v==null||v===false)continue;
    if(k==='on')for(const [e,f] of Object.entries(v))n.addEventListener(e,f);
    else n.setAttribute(k,v===true?'':v);
  }
  n.append(...kids.flat(9).filter(x=>x!=null&&x!==false).map(x=>x instanceof Node?x:String(x)));
  return n;
}
const plural=(n,one,many)=>n+' '+(n===1?one:many||one+'s');
const clock=t=>new Date(t).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});
const when=t=>{const d=new Date(t);return (d.toDateString()===new Date().toDateString()?'':d.toLocaleDateString([],{day:'numeric',month:'short'})+', ')+clock(t);};
const byState=p=>{const g={you:[],review:[],running:[],ready:[],waiting:[],later:[],done:[],dropped:[]};for(const [id,t] of Object.entries(p.tasks))(g[t.review?'review':t.state]||g.waiting).push([id,t]);return g;};
const route=()=>{const p=decodeURIComponent((EMBED?ui.at:location.hash).slice(2));return p==='machine'||p==='threads'?{view:p}:{view:'project',p:data.projects.find(x=>p==='p/'+x.path)};};
const flat=(mark,title,where,side)=>h('div.task',{},h('div.sum',{},h('span.mark.'+mark),h('span',{},title,where?h('span.where',{},where):null),h('span.where',{},side||'')));
const link=p=>'#/p/'+encodeURIComponent(p.path);
const day=d=>new Date(d+'T00:00').toLocaleDateString([],{day:'numeric',month:'short',year:'numeric'});
const spent=ts=>{const m=ts.reduce((a,t)=>a+(t.minutes||0)+(t.claim&&t.claim.live&&t.claim.since?Math.max(0,Math.round((Date.now()-new Date(t.claim.since))/6e4)):0),0);return m<1?'':m<60?m+' min':Math.floor(m/60)+' h'+(m%60&&m<6000?' '+m%60+' min':'');};
const usd=(ts,p)=>{const m=Object.entries(ts).reduce((a,[id,t])=>a+(t.cost||0)+(t.claim&&(p.costs||{})[id]||0),0);return m<.01?'':'about $'+m.toFixed(m<10?2:0);};
const DOING={job:'Running a job',agent:'Agent working',queued:'Job waiting for memory',quiet:'Agent quiet',nobody:'Nobody on it'};
const kinds=ts=>Object.entries(DOING).map(([k,v])=>[ts.filter(t=>t.doing===k).length,v.toLowerCase()]).filter(([n])=>n).map(([n,v])=>v+': '+n).join(', ');
const short=p=>p.name.replace(/^\./,'').replace(/^\d{4}-\d\d-\d\d-(.+?)(-[0-9a-f]{8})?$/,'$1');
const names=()=>{const c={};for(const p of data.projects)c[short(p)]=(c[short(p)]||0)+1;return p=>c[short(p)]>1?p.path:short(p);};
const plain=s=>s.replace(/\b([0-9a-f]{8})-[0-9a-f-]{27}\b/g,'$1').replace(/\d{4}-\d\d-\d\dT[\d:]+(?:[+-]\d\d:\d\d|Z)?/g,when);
function rows(key,list,first=5){
  const n=Math.max(first,ui.more[key]||0),left=list.length-n,go=to=>()=>{ui.more[key]=to;render(true);};
  return h('div.rows',{},left>1?list.slice(0,n):list,
    left>1?h('button.more',{'data-k':'more:'+key,on:{click:go(n+20)}},'Show '+(left>20?'20 more of '+left:left+' more'))
      :n>first&&list.length>first+1?h('button.more',{'data-k':'more:'+key,on:{click:go(0)}},'Show fewer'):null);
}

function track(p,slim){
  const g=byState(p),total=Object.keys(p.tasks).length-g.dropped.length;
  if(!total)return null;
  const done=g.done.length,now=g.running.length+g.review.length,rest=total-done-now,pct=Math.floor(100*done/total)+'% done';
  const bar=h('div.track',{role:'img','aria-label':pct,title:pct},[['done',done],['running',now],['rest',rest]].filter(([,n])=>n).map(([k,n])=>h('i.s-'+k,{style:'flex-grow:'+n})));
  if(slim)return [bar,h('span.where',{},pct,g.you.length?[', ',h('b.you',{},plural(g.you.length,'needs','need')+' you')]:now?', '+now+' in progress':g.ready.length?', '+g.ready.length+' can start':'')];
  return [bar,
    h('div.key',{},h('b',{},pct),h('span',{},h('i.done'),done+' done'),now?h('span',{},h('i.running'),now+' in progress'):null,
      rest?h('span',{},h('i.rest'),rest+' not started',g.ready.length?', '+g.ready.length+' can start now':'',g.you.length?[', ',h('b.you',{},g.you.length+(g.you.length===1?' needs you':' need you'))]:''):null)];
}
function why(id,t,p){
  const deps=t.deps.filter(d=>!p.tasks[d]||p.tasks[d].state!=='done');
  const held=t.uses.flatMap(r=>Object.entries(p.tasks).filter(([o,x])=>o!==id&&x.state==='running'&&x.uses.includes(r)).map(([o])=>o+' holds '+r));
  const st=d=>p.tasks[d]?(NAMES[p.tasks[d].state]||p.tasks[d].state).toLowerCase():'not in tasks.json';
  return {deps,held,text:[deps.length?'Waiting for '+deps.map(d=>d+' ('+st(d)+')').join(', '):'',
    held.length&&!deps.length?'Free to start, but '+held.join(' and '):''].filter(Boolean).join('. ')};
}
const t3=t=>t.claim&&data.t3&&data.t3.env&&data.t3.threads[t.claim.agent.split(':').pop().slice(0,8)];
const holder=t=>(t3(t)||{}).title||plain(t.claim.agent);
function thread(t){
  const th=t3(t);
  return th?threadLink(th):null;
}
function threadLink(th){
  const path='threads/'+data.t3.env+'/'+th.id;
  return EMBED?h('button.link',{on:{click:()=>host('ui/open-link',{url:'https://app.t3.codes/'+path}).catch(()=>{})}},th.title)
    :h('a.link',{href:'t3code://'+path,title:'Open this thread in T3 Code'},th.title);
}
function chips(t,side){
  const file=t.uses.filter(u=>u.startsWith('file:')).map(u=>u.slice(5)),prs=t.prs.filter(u=>/^https:\/\//.test(u));
  const chip=(u,text)=>EMBED?h('button.chip',{title:u,on:{click:e=>{e.preventDefault();host('ui/open-link',{url:u}).catch(()=>{});}}},text):h('a.chip',{href:u,title:u,target:'_blank',rel:'noopener'},text);
  return h('span.chips',{},side?typeof side==='string'?h('span.chip',{title:side},side):side:null,
    file.length&&t.state!=='done'?h('span.chip',{title:file.join(', ')},plural(file.length,'file')):null,
    prs.slice(0,2).map(u=>chip(u,'PR '+((u.match(/\/(?:pull|merge_requests)\/(\d+)/)||[])[1]||'link'))),prs.length>2?'+'+(prs.length-2):null);
}
function task(id,t,p,where){
  const w=why(id,t,p);
  const side=t.state==='running'?(t.claim?(t.claim.live?holder(t):'claim expired'):'no claim')
    :t.state==='done'?usd({[id]:t},p)
    :t.state==='later'?(t.later.until?'until '+day(t.later.until):'no date set'):p.stuck.includes(id)?h('span.you',{},'stuck: needs a new plan'):t.state==='waiting'?'after '+w.deps[0]+(w.deps.length>1?' and '+(w.deps.length-1)+' more':''):t.state==='ready'&&w.held.length?w.held[0]:t.state==='you'?kindOf(t):'';
  const key='t:'+p.path+':'+id,asks=['you','later'].includes(t.state)&&t.decision;
  const does=t.doing?h('span.chip',{title:t.job||''},DOING[t.doing]):null;
  return fold('task',key,false,[h('span.mark.'+(t.review?'review':t.state)),asks?h('span',{},h('span.ask',{},t.decision),h('span.where',{},(where?where+', ':'')+id)):h('span.line',{title:t.what},h('span.id',{},id),h('span.where',{},where?where+': ':'',t.what)),chips(t,does?[does,h('span.chip',{title:side},side)]:side),asks&&t.state==='later'?h('span.clip',{},'You said: '+t.later.why):null],()=>
    h('div.body',{},asks||!t.what?h('p',{},t.what||'No description.'):null,
      t.state==='you'&&(EMBED||TOKEN)?taskAnswer(id,t,p):null,
      h('dl',{},[['You answered',t.answers.map(a=>a.asked+' '+a.said+' ('+a.on+')').join('; ')],['You said',t.later&&t.later.why],['Why not moving',t.state!=='done'&&t.state!=='dropped'&&w.text],['After',t.deps.join(', ')],['Uses',t.uses.join(', ')],['Ambition',t.serves.join(', ')],['Time on it',spent([t])],['Tokens at list price',usd({[id]:t},p)],['Job',t.job],['Pull requests',t.prs.join(', ')],['Must pass',t.verify],['Check failed',t.state!=='done'&&t.failed_check],
        ['Past mistakes',Object.entries(t.asked).map(([k,v])=>k+(v?': '+v:'')).join('; ')],
        ['Held by',t.claim&&t.claim.agent+', '+(t.claim.live?'until ':'expired ')+when(t.claim.until)],['Thread',thread(t)],['Ended by',t.ended_by]]
        .filter(r=>r[1]).map(([a,b])=>[h('dt',{},a),h('dd',{},b)])),
      ['ready','you','later'].includes(t.state)?h('p',{},askButton(id,t,p)):null,
      t.failed_check&&t.state!=='done'?h('p',{},promptButton('check:'+p.path+id,'Use devloop. Task '+id+' in '+p.path+' is not done: its check `'+t.verify+'` failed with '+t.failed_check+'. Find the cause and fix it; do not weaken the check.',EMBED?'Fix this':'Copy fix prompt')):null,
      EMBED?null:trailBox(id,p)));
}
function trailBox(id,p){
  const key=p.path+'|'+id,box=h('div');
  const show=()=>{
    const t=trails[key];
    if(t.error)return box.replaceChildren(h('p.you',{},'Its record could not be read: '+t.error));
    const sec=(title,items,fmt)=>items&&items.length?[h('h3',{},title),h('div.md',{},h('ul',{},items.map(x=>h('li',{},fmt(x)))))]:[];
    const out=[...sec('Commits',t.commits,c=>[h('code',{},c.sha),' ',c.date,' ',c.subject,h('span.where',{},' '+c.repo)]),
      ...sec('Events',t.events,e=>[when(e.t),' ',e.job,' ',e.event,' ',Object.entries(e).filter(([k])=>!['t','job','event','tasks'].includes(k)).map(([k,v])=>k+' '+v).join(', ')]),
      ...sec('Decisions',t.decisions,l=>inline(l)),...sec('Log',t.log,l=>inline(l.replace(/^\s*-\s*/,''))),
      ...(t.acceptance?[h('h3',{},'Acceptance'),h('p',{},h('code',{},JSON.stringify(t.acceptance)))]:[])];
    box.replaceChildren(...(out.length?out:[h('p.dim',{},'No commit, event, decision or log line names '+id+' yet.')]));
  };
  const b=h('button.act',{'data-k':'trail:'+key,on:{click:async()=>{
    b.textContent='Reading';
    try{const r=await fetch('/api/trail?project='+encodeURIComponent(p.path)+'&task='+encodeURIComponent(id)),j=await r.json();trails[key]=r.ok?j:{error:j.error};}
    catch(e){trails[key]={error:e.message};}
    show();
  }}},'Show its record: commits, events, decisions');
  if(trails[key])show();else box.append(h('p',{},b));
  return box;
}
function fold(cls,key,openByDefault,summary,body){
  const isOpen=openByDefault?!ui.shut.has(key):ui.open.has(key);
  const d=h('details.'+cls,{open:isOpen},h('summary',{'data-k':key},summary));
  let built=false;
  const build=()=>{if(!built&&d.open){built=true;d.append(h('div',{},body()));}};
  d.addEventListener('toggle',()=>{build();const s=openByDefault?ui.shut:ui.open;s[d.open!==openByDefault?'add':'delete'](key);});
  build();
  return d;
}
function askButton(id,t,p){
  const mine=t.state!=='ready';
  return promptButton('ask:'+p.path+id,'Use devloop. '+(mine?'Task '+id+' in '+p.path+' waits on my decision: tell me what I need to decide or do.':'Claim task '+id+' in '+p.path+' and work on it.'),EMBED?(mine?'Ask in this thread':'Start in this thread'):mine?'Copy question for an agent':'Copy start prompt');
}
function promptButton(key,text,label){
  const b=h('button.act',{'data-k':key,title:text,on:{click:async()=>{
    try{if(EMBED){await host('ui/message',{role:'user',content:[{type:'text',text}]});b.textContent='Sent to this thread';}
      else{await navigator.clipboard.writeText(text);b.textContent='Prompt copied';}}
    catch(e){b.textContent='Could not '+(EMBED?'send':'copy')+': '+e.message;}
  }}},label);
  return b;
}

function answerBox(key,answers,save,prompt){
  const input=h('input',{type:'text','aria-label':'Your answer',placeholder:answers.length?'Or in your own words':'Your answer','data-k':'ans:'+key,value:ui.drafts[key]||'',on:{input:e=>{ui.drafts[key]=e.target.value;}}});
  const say=h('span.where',{role:'status'});
  const go=async a=>{
    if(!a)return input.focus();
    try{
      if(EMBED){await host('ui/message',{role:'user',content:[{type:'text',text:prompt(a)}]});say.textContent='Sent to this thread';}
      else{say.textContent=await save(a);delete ui.drafts[key];poll();}
    }catch(e){say.textContent='Not saved: '+e.message;}
  };
  input.addEventListener('keydown',e=>{if(e.key==='Enter')go(input.value.trim());});
  return h('div',{},answers.length?h('div.picks.answers',{},answers.map(([a,best])=>h('button.act',{'data-k':'pick:'+key+a,on:{click:()=>go(a)}},a,best?h('span.where',{},' recommended'):null))):null,
    h('div.answer',{},input,h('button.act',{'data-k':'save:'+key,on:{click:()=>go(input.value.trim())}},EMBED?'Send to this thread':'Save answer'),say));
}
const kindOf=t=>(data.kinds||{})[(t.ask||{}).kind]||'Not sorted yet';
function taskAnswer(id,t,p){
  const a=t.ask||{},same=x=>(a.pick||'').toLowerCase()===x.toLowerCase();
  const opts=t.step==='ok'?['Yes']:a.options&&a.options.length?a.options:a.kind==='do'?['Done']:!a.kind?[]:['Yes','No'];
  return [a.pick?h('p',{},h('b',{},'Recommended: '+a.pick),a.why?', because '+a.why:''):null,
    answerBox('t:'+p.path+id,opts.map(x=>[x,same(x)]),async x=>{const j=await write('/api/decide',{project:p.path,task:id,answer:x});return 'Saved'+(j.decision?' as '+j.decision+' in decisions.md':'');},
      x=>'Use devloop. My answer to task '+id+' in '+p.path+' ("'+(t.decision||t.what)+'"): '+x+'. Record it with `'+(t.step==='ok'?'approve '+id.replace(/-ok$/,''):'decide '+id)+' "<my words>"` and carry on.')];
}
function question(x,where){
  const q=x.kind==='question'?x.text.slice(x.source.length+2):x.text,m=q.match(/^\((\w+)\)\s*(.*)$/s),known=m&&(data.kinds||{})[m[1]];
  return fold('task','q:'+x.id,false,[h('span.mark.you'),h('span',{},h('span.ask',{},known?m[2]:q),where?h('span.where',{},where):null),h('span.chips',{},h('span.chip',{},known||'Question'))],
    ()=>h('div.body',{},EMBED||TOKEN?answerBox(x.id,[],async a=>'Saved as '+(await write('/api/answer',{project:x.source,question:q,answer:a})).decision+' in decisions.md',
      a=>'Use devloop. My answer to the open question in '+x.source+'/handoff.md ("'+q+'"): '+a+'. Record it as a decision and clear the question.'):null));
}
function asked(){
  const order=[...Object.keys(data.kinds||{}),undefined],at=([,,t])=>{const i=order.indexOf((t.ask||{}).kind);return i<0?order.length:i;};
  return data.projects.flatMap(p=>byState(p).you.map(([id,t])=>[p,id,t])).sort((a,b)=>at(a)-at(b));
}
function needs(){
  const nm=names(),out=[];
  for(const [p,id,t] of asked())out.push(task(id,t,p,nm(p)));
  const proj=src=>{const p=data.projects.find(x=>x.path===src);return p?nm(p):src;};
  for(const x of data.inbox.decisions)out.push(question(x,proj(x.source)));
  for(const x of [...data.inbox.flags.filter(f=>f.kind!=='quiet'),...data.inbox.budgets])out.push(flat('waiting',x.text,'',x.kind.replace(/_/g,' ')));
  for(const x of data.inbox.blockers)if(x.kind!=='incident'&&!/: claim by .* expired/.test(x.text))out.push(flat('you',plain(x.text),proj(x.source),x.kind.replace(/_/g,' ')));
  for(const x of data.inbox.errors)out.push(flat('you',x.text,'','could not be read'));
  return out;
}
function working(){
  const nm=names(),out=[],held=[];
  for(const p of data.projects)for(const [id,t] of byState(p).running)held.push([p,id,t]);
  const at=([,,t])=>Object.keys(DOING).indexOf(t.doing);
  held.sort((a,b)=>at(a)-at(b)).forEach(([p,id,t])=>out.push(task(id,t,p,nm(p))));
  const tasks=out.length;
  for(const r of data.timeline||[])if(r.state==='overdue')out.push(flat('you',h('span.id',{},r.job),'','past its expected end, '+when(r.due)));
  for(const r of data.ps)if(r.kind==='error')out.push(flat('you',h('span.id',{},r.id),r.detail,'error, '+r.state));
  const jobs=(data.timeline||[]).filter(r=>r.state==='running').length,queued=queue().length;
  if(jobs||queued)out.push(flat('running',h('a.link',{href:'#/machine','data-k':'jobs'},[jobs?plural(jobs,'job')+' running':'',queued?queued+' queued':''].filter(Boolean).join(', '))));
  return {rows:out,tasks,kinds:kinds(held.map(x=>x[2]))};
}
const queue=()=>data.ps.filter(r=>r.kind==='queued'||r.kind==='handoff');
function nowView(){
  const need=needs(),work=working(),nm=names(),of=k=>data.projects.flatMap(p=>byState(p)[k].map(([id,t])=>task(id,t,p,nm(p))));
  const rank=p=>{const g=byState(p);return (g.running.length+g.review.length)*1e3+g.you.length*100+g.ready.length;};
  const all=[...data.projects].sort((a,b)=>rank(b)-rank(a));
  const band=(k,list,open,n=list.length)=>list.length?fold('group','now:'+k,open,[h('span.mark.'+k),NAMES[k],h('span.dim',{},n||'')],()=>rows('now:'+k,list)):null;
  const live=p=>rank(p)||p.error||byState(p).waiting.length;
  const row=p=>h('a.proj',{href:link(p),'data-k':'row:'+p.path,title:p.path},h('span.id',{},nm(p)),
    p.error?[h('span'),h('span.where.you',{},'tasks.json could not be read')]:track(p,true)||[h('span'),h('span.where',{},'notes only')]);
  const rest=all.filter(p=>!live(p));
  return [
    h('h1',{style:'margin-bottom:16px'},need.length?plural(need.length,'thing needs','things need')+' you':'Nothing needs you right now'),
    ...finder(data.projects,()=>[
    band('you',need,true),band('review',of('review'),true),band('running',work.rows,true,[work.tasks||'',work.kinds?' ('+work.kinds+')':'']),
    band('ready',of('ready'),!need.length),band('later',of('later'),false),
    h('h2',{},'Projects'),
    data.projects.length?rows('projects',all.filter(live).map(row),8):h('p',{},'No project has a tasks.json yet. Say "use devloop" in a project to create one.'),
    rest.length?fold('group','rest',!all.some(live),['Nothing open',h('span.dim',{},rest.length)],()=>rows('rest',rest.map(row))):null,
  ])];
}
const gb=n=>(n<0.1?'under 0.1':n.toFixed(1))+' GB';
const near=p=>s=>(s.cwd||'').replace(/\\/g,'/').toLowerCase().startsWith(p.path.toLowerCase());
function uses(p){
  const all=(data.sharing||{}).jobs||[],jobs=all.filter(j=>j.project===p.path),live=data.sessions.filter(s=>s.idle_min<10&&near(p)(s)).length;
  return [jobs.length?plural(jobs.length,'job')+' using '+gb(jobs.reduce((a,j)=>a+j.used_gb,0))+' of memory':data.sharing&&all.every(j=>j.project)?'No job running':'',
    live?plural(live,'session')+' active':'',p.disk_gb!=null?gb(p.disk_gb)+' on disk':''].filter(Boolean).join(', ');
}
const KNOWN={svchost:'Windows services',MsMpEng:'Windows Defender','Memory Compression':'Windows, compressed memory',vmmem:'Docker and WSL',vmmemWSL:'Docker and WSL',explorer:'Windows Explorer'};
function sharingSection(){
  const m=data.machine,s=data.sharing,lim=m.effective_limits;
  if(!s)return null;
  const nm=names(),by={};
  for(const j of s.jobs)(by[j.project]=by[j.project]||[]).push(j);
  const sum=(js,k)=>js.reduce((a,j)=>a+j[k],0),label=k=>k?nm(data.projects.find(p=>p.path===k)||{name:k.split('/').pop(),path:k}):'project not recorded';
  const who=[...Object.entries(by).map(([k,js])=>['Jobs: '+label(k),sum(js,'used_gb'),plural(js.length,'job')+', '+gb(sum(js,'reserved_gb'))+' reserved']),
    ...s.programs.filter(x=>x.gb>=0.1).map(x=>[KNOWN[x.name]||x.name,x.gb,plural(x.count,'process','processes')])].sort((a,b)=>b[1]-a[1]);
  const slot=k=>[s.jobs.filter(j=>j.cls===k).length,lim.limits[k]];
  const disk=data.projects.filter(p=>p.disk_gb!=null).sort((a,b)=>b.disk_gb-a.disk_gb);
  const bar=(name,n,max,side)=>h('div.lane.use',{},h('span.id',{title:name},name),h('div.gauge',{role:'img','aria-label':name+': '+gb(n)},h('i',{style:'width:'+Math.min(100,100*n/max)+'%'})),h('span.where',{},h('b',{},gb(n)),side?', '+side:''));
  return [h('h2',{},'Who is using the memory'),
    rows('who',who.map(([n,x,side])=>bar(n,x,m.ram_total_gb,side)),7),
    h('h2',{},'Room for jobs'),
    kv([['Running',['light','medium','heavy'].map(k=>slot(k)[0]+' of '+slot(k)[1]+' '+k).join(', ')],
      ['Reserved by jobs',gb(sum(s.jobs,'reserved_gb'))+', using '+gb(sum(s.jobs,'used_gb'))],
      ['Kept free',lim.os_reserve_gb+' GB for the system']]),
    disk.length?[h('h2',{},'Disk used by each project'),rows('disk',disk.map(p=>bar(nm(p),p.disk_gb,disk[0].disk_gb)),6)]:null];
}
function projectView(p){
  const tabs=[['tasks','Ambitions and tasks'],...(EMBED?[]:[['notes','Notes']]),['code','Code']];
  if(!tabs.some(t=>t[0]===ui.tab))ui.tab='tasks';
  return [
    h('h1',{title:p.path,style:'margin-bottom:14px'},names()(p)),
    track(p),
    h('p.where',{},uses(p)),
    p.error?h('p.you',{},'tasks.json could not be read: '+p.error):null,
    p.problems.map(x=>h('p.you',{},plain(x))),
    h('div.tabs',{role:'tablist'},tabs.map(([k,l])=>h('button',{role:'tab','aria-selected':String(ui.tab===k),'data-k':'tab:'+k,on:{click:()=>{ui.tab=k;render(true);}}},l))),
    ui.tab==='tasks'?finder([p],()=>workView(p)):ui.tab==='code'?codeTab(p):notesView(p),
    ui.tab==='tasks'&&p.upkeep.length?fold('group','tidy:'+p.path,false,['Housekeeping',h('span.dim',{},p.upkeep.length)],()=>rows('tidy:'+p.path,p.upkeep.map(u=>flat('waiting',u)))):null,
  ];
}
const loads={},load=src=>loads[src]=loads[src]||new Promise((ok,no)=>{const s=document.createElement('script');s.src=src;s.onload=ok;s.onerror=()=>{delete loads[src];no(new Error('could not load '+src));};document.head.append(s);});
async function drawGraph(p){
  const g=graphs[p.path],against=g.against;
  if(g.busy)return;
  g.busy=true;render(true);
  try{
    const q=new URLSearchParams({project:p.path,at:g.at,against:g.against}),r=await fetch('/api/graph?'+q),j=await r.json();
    if(!r.ok)throw new Error(j.error);
    await load('/elk.bundled.js');await load('/graph.js');
    Object.assign(g,{svg:await graphSvg(j),note:j.note,places:j.places,error:'',drawn:against});
  }catch(e){Object.assign(g,{svg:'',note:'',error:e.message});}
  const held=document.activeElement!==document.body;
  g.busy=false;render(true);
  if(held&&document.activeElement===document.body)document.querySelector('[data-k="graph:at"]')?.focus({preventScroll:true});
}
function graphBox(p){
  const g=graphs[p.path]=graphs[p.path]||{at:'',against:'',places:[]},go=()=>drawGraph(p);
  const field=(k,label,list)=>h('input',{type:'text','aria-label':label,placeholder:label,list,value:g[k],'data-k':'graph:'+k,on:{input:e=>{g[k]=e.target.value.trim();},keydown:e=>{if(e.key==='Enter')go();}}});
  const pick=e=>{const a=e.target.closest('[data-at]');if(a&&!g.busy&&(e.type==='click'||e.key==='Enter'||e.key===' ')){e.preventDefault();g.at=a.dataset.at;go();}};
  const pic=h('div.scroll',{on:{click:pick,keydown:pick}});
  pic.innerHTML=g.svg||'';
  for(const a of pic.querySelectorAll('[data-at]')){a.dataset.k='box:'+a.dataset.at;a.tabIndex=0;a.style.cursor='pointer';a.setAttribute('role','button');a.setAttribute('aria-label',a.dataset.at);}
  return [h('h2',{},'Import graph'),
    h('p.dim',{},'An arrow runs from a module or file to one it imports. Red: part of a loop. Choose a box to look inside it; clear the fields for the whole project.'),
    h('div.answer',{},field('at','A module, folder or file','graph-places'),field('against','What changed since, e.g. HEAD~5'),h('button.act',{'data-k':'graph:go',on:{click:go}},g.busy?'Drawing':'Draw')),
    h('datalist',{id:'graph-places'},g.places.map(f=>h('option',{value:f}))),
    g.error?h('p.you',{},g.error):g.note?h('p.dim',{},g.note):null,
    g.svg&&g.drawn?h('p.dim',{},'Green: new. Dashed red: removed.'):null,pic];
}
function readyBox(p){
  const box=h('div'),show=kind=>{
    const r=readiness[p.path+kind];
    if(!r)return;
    if(r.error)return box.replaceChildren(h('p.you',{},r.error));
    box.replaceChildren(...(r.gaps.length?r.gaps.map(g=>h('div.task',{},h('div.sum',{},h('span.mark.you'),h('span',{},g.what),
      promptButton('ready:'+p.path+g.id,'Use devloop. In '+p.path+', to get it ready as a '+(kind==='product'?'product':'research release')+': '+g.what+'. '+g.ask,'Copy fix prompt'))))
      :[h('p.dim',{},'Found nothing missing. That is not proof it works elsewhere: try it on another computer.')]));
  };
  const pick=(kind,label)=>h('button.act',{'data-k':'ready:'+kind,on:{click:async()=>{
    box.replaceChildren(h('p.dim',{},'Looking'));
    try{const r=await fetch('/api/ready?project='+encodeURIComponent(p.path)+'&kind='+kind),j=await r.json();readiness[p.path+kind]=r.ok?j:{error:j.error};}
    catch(e){readiness[p.path+kind]={error:e.message};}
    ui.ready=kind;show(kind);}}},label);
  if(ui.ready)show(ui.ready);
  return fold('group','ready:'+p.path,false,['Ready for others?'],()=>[h('div.picks',{style:'margin-top:12px'},pick('product','Check as a product'),pick('research','Check as research')),box]);
}
function codeTab(p){return [healthView(p),EMBED?null:readyBox(p)];}
function healthView(p){
  const c=p.code;
  if(!c)return h('p.dim',{style:'margin-top:18px'},'The first scan is still running.');
  if(c.none)return h('p.dim',{style:'margin-top:18px'},c.none);
  if(c.error)return h('p.you',{style:'margin-top:18px'},'The code scan failed: '+c.error);
  const fix=(k,what)=>promptButton('fix:'+p.path+k,'Use devloop. In '+p.path+', fix this from its code health page: '+what+'. Change only what this needs and keep the behaviour the same. Run the tests, scan again with codegraph.py and separation.py, and report the count before and after. Say so if it is better left alone.',EMBED?'Fix this':'Copy fix prompt');
  const signs={eager_cycles:'in an import loop',cycles:'in an import loop',hidden:'keeps changing with',volatile:'shared, yet changes'};
  const named=k=>{const f=c.look.flatMap(x=>x.notes.filter(t=>signs[k]&&t.startsWith(signs[k])).map(t=>x.file+' '+t));return f.length?'. Files: '+f.slice(0,8).join('; ')+(f.length>8?'; and '+(f.length-8)+' more':''):'';};
  const n=c.now,row=(label,k,what,ok)=>[label,h('div.fix',{},h('div',{},String(n[k]),h('div.where',{},what)),n[k]&&!ok?fix(k,label.toLowerCase()+' ('+n[k]+'), '+what+named(k)):null)];
  const d=(x,k)=>x.before[k]===x.after[k]?String(x.after[k]):x.before[k]+' to '+x.after[k];
  const worse=x=>['eager_cycles','cycles','hidden'].some(k=>x.after[k]>x.before[k]);
  return h('div',{style:'margin-top:18px'},
    h('p.dim',{},plural(n.files,'Python file')+' with '+plural(n.edges,'import')+' between them. These point review at likely trouble; they are not a score.'),
    kv([row('Cycles at startup','eager_cycles','files that import each other as they load: break these first'),
      row('All import cycles','cycles','also counting imports made inside a function'),
      row('Hidden links','hidden','files that keep changing together without importing each other'),
      row('Links worth a look','needless','an import with only one or two users, between files that seldom change together: often fine',true),
      row('Volatile imports','volatile','a file importing one that changes far more often'),
      n.errors?row('Scan problems','errors','files the scan could not read'):null]),
    h('h2',{},'Files worth a look'),
    c.look.length?rows('look:'+p.path,c.look.map(f=>h('div.task',{},h('div.sum',{},h('span.mark'),h('span',{},f.file,h('span.where',{},' '+f.role),h('div.where',{},f.notes.join('; '))),fix(f.file,f.file+': '+f.notes.join('; '))))))
      :h('p.dim',{},'None: every file says what it is for, none is oversized and none is in an import loop.'),
    EMBED?null:graphBox(p),
    h('h2',{},'Recent untangle passes'),
    c.passes.length?kv(c.passes.slice().reverse().map(x=>[when(x.t),h('span',{class:worse(x)?'you':''},
      'cycles at startup '+d(x,'eager_cycles')+', all cycles '+d(x,'cycles')+', hidden links '+d(x,'hidden')+', imports '+d(x,'edges'))]))
      :h('p.dim',{},'None recorded yet. Each untangle receipt records these counts for the last commit and for the change.'),
    h('h2',{},'Recent speed checks'),
    c.speed.length?kv(c.speed.slice().reverse().map(x=>[when(x.t),h('span',{class:['faster','no change'].includes(x.verdict)?'':'you'},
      x.name+': '+x.verdict+', '+x.seconds.before.toFixed(2)+' s to '+x.seconds.after.toFixed(2)+' s'+(x.peak_gb?', '+Math.round(x.peak_gb.before*1024)+' MB to '+Math.round(x.peak_gb.after*1024)+' MB':''))]))
      :h('p.dim',{},'None yet. bench.py compares a benchmark in bench.json between the last commit and the change.'));
}
function finder(projects,normal){
  const list=h('div'),nm=names(),p=projects.length===1&&projects[0];
  const fill=()=>{
    const q=ui.q.trim().toLowerCase();
    if(!q)return list.replaceChildren(...normal().flat(9).filter(Boolean));
    const hit=p=>([id,t])=>(id+' '+t.what+' '+t.serves.flatMap(s=>[s,(p.ambitions[s]||{}).under||'']).join(' ')+' '+(t.claim?t.claim.agent:'')).toLowerCase().includes(q);
    const groups=Object.keys(NAMES).map(k=>[k,projects.flatMap(x=>byState(x)[k].filter(hit(x)).map(([id,t])=>task(id,t,x,p?'':nm(x))))]).filter(([,v])=>v.length);
    list.replaceChildren(...(groups.length?groups.map(([k,v])=>fold('group','q:'+k,true,[h('span.mark.'+k),NAMES[k],h('span.dim',{},v.length)],()=>rows('q:'+k,v))):[h('p.dim',{},'No task matches "'+ui.q+'".')]));
  };
  fill();
  return [h('input',{id:'q',type:'search',placeholder:p?'Find a task by name, text, ambition or agent':'Find a task in any project','aria-label':'Find a task',value:ui.q,'data-k':'q',on:{input:e=>{ui.q=e.target.value;fill();}}}),list];
}
const section=(key,p,title,tasks,open)=>tasks.length?fold('group',key+':'+p.path,open,[NAMES[key]?h('span.mark.'+key):null,title,h('span.dim',{},tasks.length)],()=>rows(key+':'+p.path,tasks.map(([id,t])=>task(id,t,p)))):null;
function workView(p){
  const g=byState(p),goals=Object.entries(p.ambitions),live=([,a])=>a.state!=='retired';
  const up=a=>a.under&&p.ambitions[a.under]&&p.ambitions[a.under].state!=='retired'?a.under:'';
  const over=([,a])=>a.state==='met'||a.state==='goals-done';
  const open=goals.filter(x=>live(x)&&!over(x)),names=new Set(open.map(([id])=>id));
  const home=t=>t.serves.find(s=>names.has(s))||'',left=[...g.review,...g.running,...g.ready,...g.waiting],of=id=>left.filter(([,t])=>home(t)===id);
  const goal=([id,a])=>{
    const mine=of(id),tasks=Object.fromEntries(a.goals.map(t=>[t,p.tasks[t]]));
    return h(up(a)?'div.goal.sub':'div.goal',{},fold('aim','goal:'+p.path+':'+id,mine.length>0,[h('span.clip',{title:a.what},h('span.id',{},id),' ',a.what),
        h('div.proj',{},h('span.where',{},{'needs-approval':h('b.you',{},'Waiting for your yes'),'needs-hash-out':'No tasks yet'}[a.state]||Object.values(tasks).filter(t=>t.state==='done').length+' of '+plural(a.goals.length,'task')+' done'+(spent(Object.values(tasks))?', '+spent(Object.values(tasks))+' spent':'')+(usd(tasks,p)?', '+usd(tasks,p)+' of tokens':'')),track({tasks},true))],
      ()=>[h('dl',{},[['Done when',a.done_when],['Limits',a.limits],['Your yes',a.yes]].filter(r=>r[1]).map(([k,v])=>[h('dt',{},k),h('dd',{},v)])),
        a.state==='needs-hash-out'?h('p',{},promptButton('go:'+p.path+id,'Use devloop. Work on ambition '+id+' in '+p.path+': '+a.what,EMBED?'Start in this thread':'Copy start prompt')):null,
        mine.length?rows('goal:'+p.path+':'+id,mine.map(([t,x])=>task(t,x,p))):null]));
  };
  const top=open.filter(([,a])=>!names.has(up(a))).flatMap(x=>[x,...open.filter(([,a])=>up(a)===x[0])]);
  const past=(key,title,list)=>list.length?fold('group',key+':'+p.path,false,[title,h('span.dim',{},list.length)],()=>rows(key+':'+p.path,list.map(([id,a])=>h('div.row',{},h('span.full',{},h('span.id',{},id),' ',a.what),
    a.evidence?h('span.where.full',{},'Shown by: '+a.evidence):null)))):null;
  if(!Object.keys(p.tasks).length&&!goals.length)return [h('p.dim',{},'No ambitions or tasks yet. Write what you want here, or tell your agent.'),aimBox(p)];
  return [section('you',p,NAMES.you,g.you,true),
    top.length||TOKEN?h('h2',{},'Ambitions'):null,top.length?rows('goals:'+p.path,top.map(goal),6):null,aimBox(p),
    section('loose',p,top.length?'Tasks without an ambition':'Open tasks',of(''),true),
    section('later',p,NAMES.later,g.later,false),
    g.done.length+g.dropped.length?fold('group','history:'+p.path,false,['History',h('span.dim',{},g.done.length+' done')],()=>[
      past('over','Finished ambitions',goals.filter(x=>live(x)&&over(x))),section('done',p,'Done tasks',[...g.done].reverse(),true),
      past('retired','Retired ambitions',goals.filter(x=>!live(x))),section('dropped',p,'Dropped tasks',[...g.dropped].reverse(),false)].filter(Boolean)):null];
}

function aimBox(p){
  if(EMBED||!TOKEN)return null;
  const key='aim:'+p.path,box=h('input',{type:'text','aria-label':'A new ambition',placeholder:'What do you want from this project? Rough is fine','data-k':key,value:ui.drafts[key]||'',on:{input:e=>{ui.drafts[key]=e.target.value;}}});
  const say=h('span.where',{role:'status'});
  const go=async()=>{
    const text=box.value.trim();
    if(!text)return box.focus();
    try{const j=await write('/api/ambition',{project:p.path,text});delete ui.drafts[key];box.value='';
      ui.open.add('goal:'+p.path+':'+j.id);say.textContent='Added as '+j.id;poll();}
    catch(e){say.textContent='Not added: '+e.message;}
  };
  box.addEventListener('keydown',e=>{if(e.key==='Enter')go();});
  return h('div.answer',{},box,h('button.act',{'data-k':'add:'+key,on:{click:go}},'Add ambition'),say);
}

function inline(s){
  return s.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map(x=>x.startsWith('`')&&x.length>2?h('code',{},x.slice(1,-1)):x.startsWith('**')&&x.length>4?h('b',{},x.slice(2,-2)):x);
}
function md(lines){
  const out=[];let list=null,item=null;
  for(const l of lines){
    const m=l.match(/^\s*[-*] (.*)/),t=l.match(/^#+ (.*)/);
    if(t){out.push(h('h3',{},inline(t[1])));list=null;}
    else if(m){if(!list)out.push(list=h('ul'));list.append(item=h('li',{},inline(m[1])));}
    else if(!l.trim())list=null;
    else if(list)item.append(' ',...inline(l.trim()));
    else out.push(h('p',{},inline(l)));
  }
  return h('div.md',{},out);
}
function notesView(p){
  return [h('div.picks',{role:'group','aria-label':'Which notes',style:'margin-top:18px'},[['handoff','Handoff'],['log','Log'],['decisions','Decisions'],['lessons','Lessons']].map(([k,l])=>h('button.act',{'aria-pressed':String(ui.note===k),'data-k':'note:'+k,on:{click:()=>{ui.note=k;render(true);}}},l))),notesTab(p)];
}
function lessonsList(p,l){
  const by={};for(const e of l.lints)(by[e.category]=by[e.category]||[]).push(e);
  const auto=e=>e.how!=='manual',[now,before]=l.again,share=x=>x.known+' ('+Math.round(100*x.known/x.found)+'%)';
  return [h('p.dim',{},plural(l.lints.length,'lint')+', '+l.lints.filter(auto).length+' checked automatically'+(l.imports.length?', with those of '+l.imports.join(', '):'')+'. '+(now.found?'Review findings in the last two weeks: '+now.found+', '+share(now)+' already on this list'+(before.found?' (the two weeks before: '+before.found+', '+share(before)+').':'.'):'No review findings in the last two weeks.')),
    Object.entries(by).map(([c,es])=>fold('group','les:'+p.path+c,false,[c[0].toUpperCase()+c.slice(1),h('span.dim',{},es.length)],()=>rows('les:'+p.path+c,es.map(e=>
      fold('task','le:'+p.path+e.id,false,[h('span.mark.'+(auto(e)?'done':'waiting')),h('span.line',{title:e.title},h('span.id',{},e.id),e.title),h('span.chips',{},e.again?h('span.chip.you',{},'missed again'):null,h('span.chip',{},auto(e)?'automatic':'asked'),h('span.chip',{},e.project))],
        ()=>h('div.body',{},h('p',{},inline(e.body)),e.again&&!auto(e)?h('p',{},promptButton('auto:'+p.path+e.id,'Use devloop. Lint '+e.id+' ('+e.title+') was broken again in '+p.path+'. Give it a **Pattern:** or a check in autolint.py that catches the recorded mistake, try it on the existing code, and keep it only if its hits are real.',EMBED?'Make it automatic':'Copy prompt to automate it')):null))))))];
}
function notesTab(p){
  const n=notes[p.path],file={handoff:'handoff.md',log:'context.md',decisions:'decisions.md'}[ui.note];
  if(!n||Date.now()-n.at>30000)loadNotes(p);
  if(!n)return h('div.skel');
  if(n.error)return h('p.you',{},'Notes could not be read: '+n.error);
  if(ui.note==='lessons')return lessonsList(p,n.lessons);
  const lines=n[ui.note];
  if(!lines.length)return h('p.dim',{},'This project has no '+file+'.');
  if(ui.note==='handoff')return md(lines);
  if(ui.note==='decisions'){
    const list=lines.filter(l=>/^\|\s*D\d/.test(l)).map(l=>l.split(/(?<!\\)\|/).slice(1,-1).map(c=>c.trim())).reverse();
    if(!list.length)return md(lines);
    return rows('d:'+p.path,list.map(([id,date,who,what,why])=>fold('task','d:'+p.path+id,false,[h('span'),h('span',{},h('span.id',{},id),h('span.where',{},who)),h('span.where',{},date),h('span.clip',{},inline(what||''))],()=>h('div.body',{},h('p',{},inline(what||'')),why?h('p.dim',{},'Why: ',inline(why)):null))),10);
  }
  const dated=/^(#+ |[-*] +\**\d|\d{4}-\d\d-\d\d)/,start=lines.some(l=>dated.test(l))?dated:/^[-*] /,entries=[];
  for(const l of lines)if(start.test(l)||!entries.length)entries.push([l]);else entries[entries.length-1].push(l);
  return rows('log:'+p.path,entries.reverse().map(e=>{
    const text=e.join(' ').replace(/^[#*\s-]+/,''),[date]=text.match(/^(\d{4}-\d\d-\d\d|\d{1,2} [A-Z][a-z]{2}(?: \d{4})?)\b/)||['Note'];
    return fold('task','l:'+p.path+text.slice(0,80),false,[h('span'),h('span.id',{},date),h('span'),h('span.clip',{},date==='Note'?text:text.slice(date.length).replace(/^[\s:,*]+/,''))],()=>h('div.body',{},md(e)));
  }),10);
}
async function loadNotes(p){
  if(notes.busy)return;
  notes.busy=true;
  try{const r=await fetch('/api/notes?project='+encodeURIComponent(p.path)),j=await r.json();notes[p.path]={...j,at:Date.now()};}
  catch(e){notes[p.path]={error:e.message,at:Date.now()};}
  notes.busy=false;render(true);
}

const kv=rows=>h('dl.kv',{},rows.filter(r=>r&&r[1]!=null&&r[1]!=='').map(([a,b])=>[h('dt',{},a),h('dd',{},b)]));
function jobsSection(){
  const runs=data.timeline||[];
  if(!runs.length)return null;
  const now=Date.now(),t0=now-864e5,pct=t=>Math.max(0,Math.min(100,(new Date(t).getTime()-t0)/864e5*100));
  const lanes={};for(const r of runs)(lanes[r.job]=lanes[r.job]||[]).push(r);
  const order=rs=>['overdue','running','failed','ok'].indexOf(rs[rs.length-1].state);
  const lane=([job,rs])=>{
    const last=rs[rs.length-1],bad=last.state==='failed'||last.state==='overdue';
    return h('div.lane',{},h('span.id',{title:job},job),
      h('div.bar',{},rs.map(r=>{const a=pct(r.start||r.end),b=r.end?pct(r.end):100;
        return h('i.'+r.state,{style:'left:'+a+'%;width:calc('+(b-a)+'% + 3px)',title:job+': '+(r.start?'from '+when(r.start):'')+(r.end?' to '+when(r.end):', still going')+(r.note?' ('+r.note+')':'')});}),
        last.due&&!last.end?h('b',{style:'left:'+pct(last.due)+'%',title:'Expected end '+when(last.due)}):null),
      h(bad?'span.where.you':'span.where',{title:last.note},{running:'running',overdue:'past its expected end',failed:'failed',ok:'finished'}[last.state]+(last.note&&!/^(rc 0|end)$/.test(last.note)?', '+last.note:'')),
      bad?h('span.after',{},promptButton('job:'+job,'Use devloop. The job '+job+(last.state==='failed'?' failed ('+last.note+')':' is past its expected end')+'. Read its output, say why, and fix the cause before running it again.',EMBED?'Fix this':'Copy fix prompt')):null);
  };
  return h('section',{},h('h2',{},'Jobs, last 24 hours'),
    h('div.lane.axis',{'aria-hidden':'true'},h('span'),h('div',{},h('span',{},'24 h ago'),h('span',{},'12 h ago'),h('span',{},'now')),h('span')),
    rows('lanes',Object.entries(lanes).reverse().sort(([,a],[,b])=>order(a)-order(b)).map(lane),8),
    queue().length?[h('h2',{},'Queued'),rows('queue',queue().map(r=>flat('waiting',h('span.id',{},r.id),r.detail,r.kind+', '+r.state)))]:null);
}
function learningSection(){
  const l=data.learning;
  if(!l)return null;
  const max=Math.max(1,...l.weeks.flatMap(w=>[w.found,w.repeats,w.lessons])),hi=n=>'height:'+(100*n/max)+'%';
  const said=w=>'Week of '+w.start+': '+w.found+' found, '+w.repeats+' repeats, '+w.lessons+' lessons written';
  return h('section',{},h('h2',{},'Are the agents getting better?'),
    h('p.lede',{},'Each week: mistakes found, mistakes a written lesson should already have caught, and lessons written. Fewer repeats while lessons keep coming means the lessons work.'),
    h('div.weeks',{role:'img','aria-label':l.weeks.map(said).join('; ')},l.weeks.map(w=>h('div',{title:said(w)},h('i',{style:hi(w.found)}),h('i.r',{style:hi(w.repeats)}),h('i.l',{style:hi(w.lessons)})))),
    h('div.key',{},h('span',{},h('i'),'found'),h('span',{},h('i.r'),'repeats'),h('span',{},h('i.l'),'lessons written'),h('span',{},'8 weeks, oldest first')),
    kv([['Open lessons',l.open+(l.oldest_days!=null?', the oldest '+plural(l.oldest_days,'day')+' old':'')],['Repeats, last 30 days',l.repeats],
      ['Caught by hooks, last 30 days',l.hits],['Lessons checked automatically',l.enforced[0]+' of '+l.enforced[1]],
      l.make_check.length?['Repeated twice, still checked by hand',h('span',{title:l.make_check.join(', ')},plural(l.make_check.length,'lesson'))]:null,
      ...Object.entries(l.timing).map(([c,[n,m]])=>[c[0].toUpperCase()+c.slice(1)+' jobs take','x'+m+' of their estimate ('+plural(n,'job')+')'])]));
}
function machineView(){
  const m=data.machine,hl=data.health,used=m.ram_total_gb?Math.round(100*(1-m.ram_free_gb/m.ram_total_gb)):0;
  const kind=k=>data.ps.filter(r=>r.kind===k),bad=s=>/down|error|stopped/.test(s);
  const inc=data.inbox.blockers.filter(x=>x.kind==='incident');
  const timers=hl.timer&&hl.timer.folders?Object.entries(hl.timer.folders):[];
  const upkeep=['memory','skills'].flatMap(k=>Array.isArray(hl[k])?hl[k]:hl[k]&&hl[k].error?[k+': '+hl[k].error]:[]).map(x=>typeof x==='string'?x:JSON.stringify(x));
  const today=data.sessions.filter(s=>s.idle_min<1440),recent=today.filter(s=>s.idle_min<120).sort((a,b)=>a.idle_min-b.idle_min);
  const queued=timers.filter(([,t])=>{const [a,b]=t.done.split('/');return a!==b;}),empty=timers.filter(x=>!queued.includes(x)).map(([n])=>n);
  const agents=kind('agent'),svc=kind('service');
  return [
    h('h1',{},'Machine'),
    h('p.lede',{},m.ram_free_gb+' GB of '+m.ram_total_gb+' GB memory free. '+(m.active_slots||m.queued_jobs?plural(m.active_slots,'job')+' running, '+m.queued_jobs+' queued.':'No job is running.'),' ',Object.entries(m.disks||{}).map(([d,gb])=>d+' has '+gb+' GB free').join(', '),'.'),
    h('div.gauge'+(used>=85?'.hot':''),{role:'img','aria-label':used+'% of memory used'},h('i',{style:'width:'+used+'%'})),
    [...svc,...agents].filter(r=>bad(r.state)).map(r=>h('p.you',{},plain(r.id+': '+r.state))),
    sharingSection(),
    jobsSection(),
    settingsSection(),
    loopSection(),
    fold('group','details',false,['Add-ons, services and sessions'],()=>h('div.cols',{},
      h('section',{},h('h2',{},'Installed'),kv([['Add-ons',data.config.modules.join(', ')||'none'],
        m.env_overrides.length?['Limits set by environment',m.env_overrides.join(', ')]:null,data.config.autonomy?['Autonomy',data.config.autonomy]:null])),
      svc.length||agents.length?h('section',{},h('h2',{},'Services and agents'),kv([...svc,...agents].map(r=>[r.id,[h('span',{class:bad(r.state)?'you':''},plain(r.state)),r.detail?h('div.where',{title:r.detail},plain(r.detail)):null]]))):null,
      timers.length?h('section',{},h('h2',{},'Commit queues'),kv([...queued.map(([n,t])=>{const [a,b]=t.done.split('/');return [n,(b-a)+' waiting'+(!t.due?'':new Date(t.due)<new Date()?', due now':', next '+when(t.due))];}),
        empty.length?['Empty',empty.join(', ')]:null])):null,
      today.length?h('section',{},h('h2',{},'Sessions today'),kv([...recent.map(s=>[s.sid8,[s.cwd||'unknown folder',h('div.where',{},s.idle_min<2?'active now':'idle '+(s.idle_min<60?s.idle_min+' min':Math.round(s.idle_min/60)+' h'))]]),
        today.length>recent.length?['Idle 2 h or more',plural(today.length-recent.length,'session')]:null])):null)),
    fold('group','upkeep',false,['Lessons and upkeep'],()=>[learningSection(),
    inc.length?fold('group','inc',false,['Open lessons',h('span.dim',{},inc.length)],()=>[h('p.dim',{},'Failures and review findings that still need a check or a written lesson.'),rows('inc',inc.map(x=>h('div.row',{},h('span',{},x.text),h('span.where',{},x.source))))]):null,
    upkeep.length?fold('group','notes',false,['Notes and skills to tidy',h('span.dim',{},upkeep.length)],()=>rows('notes',upkeep.map(x=>h('div.row',{},h('span.full',{},x))))):null]),
    Object.entries(data.errors).map(([k,v])=>h('p.you',{},k+' could not be read: '+v)),
  ];
}

const STEPS={lints:'Read the lessons that fit before starting',speed:'Check nothing with a benchmark got slower',triage:'A triage agent sorts the findings first',untangle:'Untangle the code that was touched',learn:'Turn each mistake into a lesson',docs:'Update the docs the change made stale',last_review:'Review the fixes once more',tests:'Run lint and tests before the commit'};
const PRESETS={full:'Everything','no-triage':'No triage'},REVIEWS={panel:'Two models',self:'One model',off:'Off'};
const VALUES={normal:'Normal',high:'Sooner',low:'Later',mixed:'Mixed: short jobs pass, long ones still get their turn',arrival:'First come, first served',shortest:'Shortest first'};
function settingsSection(){
  if(EMBED||!TOKEN)return null;
  const f=data.settings_form,at=ui.setAt||'',every={...f.defaults,...f.machine},base=at?every:f.defaults,nm=names();
  const d=ui.set||{...every,...(at?f.projects[at]:{})},edit=(x,say)=>{ui.set=x&&{...d,...x};ui.setShown=null;ui.setSay=say||'';ui.setBusy=false;render(true);};
  const keys=Object.keys(f.values).filter(k=>!(at&&f.machine_only.includes(k))),yes=k=>f.values[k][0]===true,no=k=>f.values[k][0]===false,own=k=>at&&d[k]!==base[k]?h('span.dim',{},'only here'):null;
  const box=k=>h('label.pick',{},h('input',{type:'checkbox',checked:d[k],'data-k':'set:'+k,on:{change:e=>edit({[k]:e.target.checked})}}),h('span',{},f.words[k]),own(k));
  const pick=k=>h('div.picks',{role:'group','aria-label':f.words[k]},h('span',{},f.words[k]),f.values[k].map(v=>h('button.act',{'aria-pressed':String(v===d[k]),'data-k':'set:'+k+v,on:{click:()=>edit({[k]:v})}},VALUES[v]||v)),own(k));
  const send=async diff=>{
    const set=keys.map(k=>k+'='+(d[k]===base[k]?'default':d[k]===true?'on':d[k]===false?'off':d[k]));
    ui.setBusy=true;render(true);
    try{
      const r=await write('/api/settings',{project:at,set,...(diff?{diff}:{})});
      if(r.applied)await poll(true);
      if(r.applied||!r.diff)edit(null,r.applied?'Applied. New sessions use it.':'Nothing to change.');else{ui.setShown=r;ui.setBusy=false;render(true);}
    }catch(e){edit({},'Not applied: '+e.message);}
    const go=document.querySelector('[data-k="set:go"]');if(go)go.focus({preventScroll:true});
  };
  const changed=Object.keys(f.machine).length+Object.keys(f.projects).filter(k=>Object.keys(f.projects[k]).length).length,shown=ui.setShown;
  return fold('group','settings',false,['Settings',h('span.dim',{},changed?plural(changed,'change')+' from the defaults':'defaults')],()=>[
    h('fieldset',{disabled:ui.setBusy},
    h('label.picks',{},h('span',{},'For'),h('select',{'data-k':'set:at',on:{change:e=>{ui.setAt=e.target.value;edit(null);}}},h('option',{value:'',selected:!at},'every project'),data.projects.map(p=>h('option',{value:p.path,selected:p.path===at},nm(p))))),
    h('h3',{},'Checks'),keys.filter(yes).map(box),h('h3',{},'Job queue'),keys.filter(k=>!yes(k)&&!no(k)).map(pick),
    h('h3',{},'House rules'),h('p.dim',{},'How agents write code and commits. All off until you choose them.'),keys.filter(no).map(box),
    shown?h('pre',{},shown.diff):null,
    h('div.picks',{},h('button.act',{'data-k':'set:go',on:{click:()=>send(shown&&shown.diff)}},shown?'Apply this change':'Preview the change'),h('span.dim',{role:'status'},ui.setSay||'')))]);
}
function loopSection(){
  if(EMBED||!TOKEN)return null;
  const f=data.loop_form,d=ui.loop||{preset:f.preset,steps:f.steps},edit=(x,say)=>{ui.loop=x&&{...d,shown:null,...x};ui.loopSay=say||'';ui.loopBusy=false;render(true);};
  const picks=(name,opts,names,cur,go)=>h('div.picks',{role:'group','aria-label':name},h('span',{},name),opts.map(k=>h('button.act',{'aria-pressed':String(k===cur),'data-k':'loop:'+name+k,on:{click:()=>go(k)}},names[k]||k)));
  const send=async diff=>{
    const base=f.presets[d.preset],set=Object.keys(base).filter(k=>d.steps[k]!==base[k]).map(k=>k+'='+(d.steps[k]===true?'on':d.steps[k]===false?'off':d.steps[k]));
    ui.loopBusy=true;render(true);
    try{
      const r=await write('/api/loop',{preset:d.preset,set,...(diff?{diff}:{})});
      if(r.applied)await poll(true);
      edit(r.diff&&!r.applied?{shown:r}:null,r.applied?'Applied. New sessions use it; one already running sees it at its next status check.':r.diff?'':'This is already your loop.');
    }catch(e){edit({},'Not applied: '+e.message);}
    const go=document.querySelector('[data-k="loop:go"]');if(go)go.focus({preventScroll:true});
  };
  return fold('group','loop',false,['Your loop',h('span.dim',{},data.config.loop)],()=>[
    h('p.dim',{},'Which steps run on every change. Gates and tasks that require a step keep it.'),
    h('fieldset',{disabled:ui.loopBusy},picks('Start from',Object.keys(f.presets),PRESETS,d.preset,k=>edit({preset:k,steps:f.presets[k]})),
    picks('Review by',f.review,REVIEWS,d.steps.review,k=>edit({steps:{...d.steps,review:k}})),
    Object.keys(d.steps).filter(k=>k!=='review').map(k=>h('label.pick',{},h('input',{type:'checkbox',checked:d.steps[k],'data-k':'loop:'+k,on:{change:e=>edit({steps:{...d.steps,[k]:e.target.checked}})}}),STEPS[k]||k)),
    d.shown?h('pre',{},d.shown.diff):null,
    h('div.picks',{},d.shown?h('button.act',{'data-k':'loop:go',on:{click:()=>send(d.shown.diff)}},'Apply this change'):h('button.act',{'data-k':'loop:go',on:{click:()=>send()}},'Preview the change'),h('span.dim',{role:'status'},ui.loopSay||'')))]);
}

const THREAD={asking:['you','asking you since'],failed:['you','failed'],working:['running','working since'],job:['review','waiting for a job since'],idle:['waiting','idle since']};
function threadsView(){
  const all=data.threads||[],n=k=>all.filter(t=>t.state===k).length,total=all.reduce((a,t)=>a+(t.cost||0),0);
  const proj=Object.fromEntries(data.projects.map(p=>[p.path,p])),nm=names(),money=n=>n<.01?'':'about $'+n.toFixed(n<10?2:0);
  const where=t=>{const by={};for(const x of t.tasks||[])(by[x.project]=by[x.project]||[]).push(x.id);
    return Object.keys(by).length?Object.entries(by).map(([p,ids],i)=>[i?', ':'',h('a.link',{href:link(proj[p]),'data-k':'th:'+(t.id||t.title)+p},nm(proj[p])),': '+ids.join(', ')]):(t.cwd||'').split(/[\\/]/).filter(Boolean).slice(-1).map(name=>short({name}));};
  const row=t=>{const [mark,text]=THREAD[t.state];
    return h('div.task.thread',{},h('div.sum',{},h('span.mark.'+mark),h('span',{},t.id&&data.t3.env?threadLink(t):h('span.id',{},t.title),h('span.where',{},where(t))),
      h('span.where',{title:t.model||''},[t.since?text+' '+when(t.since):text.replace(' since',''),money(t.cost||0)].filter(Boolean).join(', ')),
      t.said?h('span.clip',{title:t.said},h('span.where',{},'Stopped: '+t.said)):null));};
  return [h('h1',{},'Threads'),
    h('p.lede',{},all.length?[n('working')+' working, '+n('job')+' waiting for a job, '+n('idle')+' idle. ',n('asking')+n('failed')?h('b.you',{},plural(n('asking')+n('failed'),'needs','need')+' you. '):'',total>=.01?'Claude Code tokens in the last 24 hours: '+money(total)+' at list price.':'']:'No agent thread was active in the last 24 hours.'),
    all.length?rows('threads',all.map(row),15):null];
}
function rail(r){
  const nm=names(),item=(href,text,cur,badges)=>h('a',{href,'aria-current':cur?'page':null,'data-k':href},h('span',{},text),badges);
  const badge=p=>{const g=byState(p);return ['you','running','review','ready'].filter(k=>g[k].length).slice(0,1).map(k=>h('span.n.'+k,{title:NAMES[k]},g[k].length));};
  const live=data.projects.filter(p=>badge(p).length||(r.p&&r.p.path===p.path));
  $('rail').replaceChildren(h('div.brand',{},logo(),h('b',{},'agentroof')),
    item('#/','Now',!r.p&&r.view==='project'),item('#/threads','Threads',r.view==='threads'),...live.map(p=>item(link(p),nm(p),r.p&&r.p.path===p.path,badge(p))),h('hr'),
    item('#/machine','Machine',r.view==='machine'),
    h('div',{id:'foot'},h('span',{title:'Machine facts read '+when(data.generated_at)},'Updated '+clock(data.generated_at)),EMBED?h('button',{'data-k':'refresh',on:{click:()=>poll(true)}},'Refresh'):null,
      hostModes.includes('fullscreen')&&hostMode!=='fullscreen'?h('button',{'data-k':'full',on:{click:()=>host('ui/request-display-mode',{mode:'fullscreen'})}},'Expand'):null,
      alertsButton()));
}
function alertsButton(){
  if(EMBED||!TOKEN)return null;
  const perm='Notification' in window?Notification.permission:'denied';
  const ask=async()=>{if(perm==='default')await Notification.requestPermission();};
  const flip=async on=>{
    let err='';
    try{await write('/api/quiet',{on});if(!on)await ask();}catch(e){err='Alerts could not be changed: '+e.message;}
    await poll();render(true);
    if(err)$('alert').textContent=err;
  };
  return [h('button',{'data-k':'alerts',on:{click:()=>flip(!data.quiet)},
      title:data.quiet?'Every agentroof alert is off. Click to turn alerts back on.':'Alerts for new questions, failed or late jobs and results. Click to turn every agentroof alert off.'},
    data.quiet?'Alerts off':'Alerts on'),
    !data.quiet&&perm==='default'?h('button',{'data-k':'allow',title:'Show these alerts on this computer\'s desktop too',on:{click:async()=>{await ask();render(true);}}},'Allow desktop alerts'):null];
}
const SEEN='devloop-alerted';
function alertsTick(){
  if(EMBED||!data||!data.alerts||!('Notification' in window))return;
  const ids=data.alerts.map(a=>a.id),raw=localStorage.getItem(SEEN),seen=new Set(raw?JSON.parse(raw):ids);
  const fresh=data.alerts.filter(a=>!seen.has(a.id));
  if(fresh.length&&!data.quiet&&Notification.permission==='granted'){
    for(const a of fresh.slice(0,3))new Notification('agentroof',{body:a.text,tag:a.id,icon:'/icon.svg'});
    if(fresh.length>3)new Notification('agentroof',{body:(fresh.length-3)+' more on the dashboard',tag:'more'});
  }
  localStorage.setItem(SEEN,JSON.stringify(ids));
}
async function write(path,body){
  const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Devloop-Token':TOKEN},body:JSON.stringify(body)}),j=await r.json();
  if(!r.ok)throw new Error(j.error);
  return j;
}
function logo(){
  const NS='http://www.w3.org/2000/svg',s=document.createElementNS(NS,'svg');
  s.setAttribute('viewBox','0 0 24 24');s.setAttribute('aria-hidden','true');
  for(const [n,a] of [['path',{d:'M16.6 5.4A8 8 0 1 0 19.9 12',fill:'none',stroke:'currentColor','stroke-width':'2.6','stroke-linecap':'round'}],['circle',{cx:19.9,cy:12,r:2.6,fill:'var(--work)'}]]){
    const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);s.append(e);}
  return s;
}
function render(force){
  if(!data)return;
  const r=route(),key=r.view==='machine'?JSON.stringify(data):JSON.stringify([data.projects,data.inbox,data.ps,data.t3,data.quiet,data.threads]);
  if(!force&&key===seen){$('foot').firstChild.textContent='Updated '+clock(data.generated_at);return;}
  seen=key;
  const at=document.activeElement,k=at&&at.dataset.k,sel=at&&at.selectionStart;
  rail(r);
  $('main').replaceChildren(...[r.view==='machine'?machineView():r.view==='threads'?threadsView():r.p?projectView(r.p):nowView()].flat(9).filter(x=>x!=null&&x!==false));
  document.title=(r.p?names()(r.p):r.view==='machine'?'Machine':r.view==='threads'?'Threads':'Now')+' | agentroof';
  const back=k&&document.querySelector('[data-k="'+CSS.escape(k)+'"]');
  if(back){back.focus({preventScroll:true});if(sel!=null)back.setSelectionRange(sel,sel);}
}

async function poll(refresh){
  clearTimeout(timer);
  try{
    if(EMBED){
      const r=await host('resources/read',{uri:'ui://devloop/dashboard'});
      data=JSON.parse(new DOMParser().parseFromString(r.contents[0].text,'text/html').getElementById('boot').textContent);render();
    }else{
      const r=await fetch('/api/snapshot'+(refresh?'?refresh=1':''),{headers:tag?{'If-None-Match':tag}:{},cache:'no-store'});
      if(r.status!==304){const j=await r.json();if(!r.ok)throw new Error(j.error);tag=r.headers.get('ETag');data=j;render();alertsTick();}
    }
    $('alert').textContent='';
  }catch(e){$('alert').textContent=e instanceof TypeError?'The dashboard has stopped. Start it again with: python tools/devloop.py dashboard':'Could not refresh: '+e.message;}
  if(!EMBED)timer=setTimeout(poll,document.hidden?60000:5000);
}

const waiting=new Map();let nextId=1;
const post=m=>window.parent.postMessage({jsonrpc:'2.0',...m},'*');
const host=(method,params)=>new Promise((ok,no)=>{const id=nextId++;waiting.set(id,{ok,no});post({id,method,params});});
function theme(c){
  if(!c)return;
  const css=document.documentElement.style,v=(c.styles&&c.styles.variables)||{};
  if(c.theme)css.colorScheme=c.theme;
  for(const [mine,theirs] of [['--ink','--color-text-primary'],['--dim','--color-text-secondary'],['--line','--color-border-primary'],['--panel','--color-background-secondary'],['--bg','--color-background-primary'],['--body','--font-sans'],['--mono','--font-mono']])if(v[theirs])css.setProperty(mine,v[theirs]);
  if(c.availableDisplayModes)hostModes=c.availableDisplayModes;
  if(c.displayMode)hostMode=c.displayMode;
}
async function embed(){
  document.documentElement.classList.add('embed');
  window.addEventListener('message',e=>{
    if(e.source!==window.parent||!e.data||e.data.jsonrpc!=='2.0')return;
    const m=e.data,w=waiting.get(m.id);
    if(w&&!m.method){waiting.delete(m.id);m.error?w.no(new Error(m.error.message)):w.ok(m.result);}
    else if(m.method==='ui/notifications/host-context-changed'){theme(m.params);render(true);}
    else if(m.method&&m.id!=null)post({id:m.id,result:{}});
  });
  const r=await host('ui/initialize',{protocolVersion:'2026-01-26',appInfo:{name:'agentroof',version:'1'},appCapabilities:{availableDisplayModes:['inline','fullscreen']}});
  theme(r.hostContext);
  post({method:'ui/notifications/initialized',params:{}});
  new ResizeObserver(()=>post({method:'ui/notifications/size-changed',params:{height:Math.ceil($('app').getBoundingClientRect().height)}})).observe($('app'));
  render(true);
}

data=JSON.parse($('boot').textContent);
const moved=()=>{ui.q='';render(true);scrollTo(0,0);};
window.addEventListener('hashchange',moved);
// In a srcdoc frame a "#" link resolves against the host's address and would leave the page.
if(EMBED)document.addEventListener('click',e=>{const a=e.target.closest('a[href^="#"]');if(a){e.preventDefault();ui.at=a.getAttribute('href');moved();}});
document.addEventListener('keydown',e=>{if(e.key==='/'&&$('q')&&document.activeElement!==$('q')){e.preventDefault();$('q').focus();}});
render(true);
alertsTick();
if(EMBED)embed();
else{poll();document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll();});}
</script>
</body>
</html>
"""
