import Center,{channels} from './Center'
import Discover from './Discover'
import {useEffect,useMemo,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {createChart,CandlestickSeries,ColorType,HistogramSeries,LineSeries,type Time,type UTCTimestamp} from 'lightweight-charts'

type N=number|null
type Bar={time:string,open:number,high:number,low:number,close:number,volume?:N}
type Quote={s:string,name:string,group:string,unit:string,price:N,at:N,checked:N,status:string,source:string,url:string,local:N,idr:N,day:string|null,bars:Bar[],signal:string,trigger:N,invalid:N,reason:string}
type Position={origin?:{key:string,item:number,title:string,label:string,stamp:string},unit:string,id:number,s:string,qty:number,entry:number,fx:number,fee:number,at:number,pnl:N,closed:N,exit:N}
type State={intel:Feed,scanner:Feed,settings:Settings,csrf:string,now:number,watch:string[],quotes:Quote[],brief:string[],positions:Position[],notes:{id:number,s:string,text:string,at:number}[]}
type Actions={locked:boolean,send:(body:object)=>Promise<boolean>}
const fmt=(x:N,d= x!=null && Math.abs(x)<1?8:4)=>x==null||!Number.isFinite(x)?'—':x.toLocaleString('en-US',{maximumFractionDigits:d})
const rp=(x:N)=>x==null?'—':'Rp '+fmt(x,0)
const tone=(x:N)=>!x?'':x>0?'up':'down'
const stamp=(t:N)=>t==null?'—':new Date(t*1000).toLocaleString('en-GB',{timeZone:'Asia/Jakarta',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit'})+' WIB'
const stale=(q:Quote)=>['Missing','Stale'].includes(q.status)||q.price==null
function Return({v}:{v:N}){return <span className={tone(v)}>{v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%'}</span>}
type Candle=Omit<Bar,'time'>&{time:string|UTCTimestamp}
type Slice={bars:Candle[],status:string,source:string,checked:N}
function weekly(days:Bar[]){
 const out:Bar[]=[]
 for(const b of days){
  const date=new Date(b.time)
  date.setUTCDate(date.getUTCDate()-(date.getUTCDay()+6)%7)
  const time=date.toISOString().slice(0,10),w=out.at(-1)
  if(!w||w.time!==time)out.push({...b,time})
  else{
   w.high=Math.max(w.high,b.high);w.low=Math.min(w.low,b.low);w.close=b.close
   w.volume=w.volume==null||b.volume==null?null:w.volume+b.volume
  }
 }
 return out
}
function indicators(bars:Candle[]){
 let sum=0,ema=0,gain=0,loss=0
 return bars.map((b,i)=>{
  const delta=i?b.close-bars[i-1].close:0
  gain=(i<=14?gain:gain*13/14)+Math.max(delta,0)/14
  loss=(i<=14?loss:loss*13/14)+Math.max(-delta,0)/14
  sum+=b.close-(bars[i-20]?.close??0)
  ema=i<9?sum/9:ema+(b.close-ema)*.2
  return {...b,sma:i>=19?sum/20:null,ema:i>=8?ema:null,rsi:i<14?null:gain+loss?100*gain/(gain+loss):50}
 })
}
const candleTime=(t:Time)=>typeof t==='number'?new Date(t*1000).toLocaleString('en-GB',{timeZone:'Asia/Jakarta',month:'short',day:'2-digit',hour:'2-digit',minute:'2-digit'})+' WIB':typeof t==='string'?t:`${t.year}-${t.month}-${t.day}`
function Chart({q,offline}:{q:Quote,offline:boolean}){
 const [tf,change]=useState('Daily'),[slice,load]=useState<Slice>(),[failed,fail]=useState(false)
 const [sma,toggleS]=useState(false),[ema,toggleE]=useState(false),[range,zoom]=useState(30)
 const intraday=tf==='1h'||tf==='5m'
 useEffect(()=>{
  if(!intraday)return
  let active=true
  async function refresh(){
   if(document.hidden)return
   try{
    const result=await request('bars?s='+encodeURIComponent(q.s)+'&tf='+tf)
    if(!Array.isArray(result.bars))throw Error()
    if(active){load(result);fail(false)}
   }catch{if(active)fail(true)}
  }
  void refresh();const timer=setInterval(refresh,60000)
  document.addEventListener('visibilitychange',refresh)
  return()=>{active=false;clearInterval(timer);document.removeEventListener('visibilitychange',refresh)}
 },[tf,q.s])
 const bars=intraday?slice?.bars??[]:tf==='Weekly'?weekly(q.bars):q.bars
 const data=JSON.stringify(indicators(bars).slice(-range))
 const rows=useMemo(()=>JSON.parse(data) as ReturnType<typeof indicators>,[data])
 const el=useRef<HTMLDivElement>(null),[focus,set]=useState<number>()
 useEffect(()=>{
  set(undefined)
  if(!el.current||!rows.length)return
  const chart=createChart(el.current,{autoSize:true,layout:{background:{type:ColorType.Solid,color:'#10171d'},textColor:'#a2b4c0',fontSize:11},grid:{vertLines:{visible:false},horzLines:{color:'#223039'}},timeScale:{borderVisible:false,minBarSpacing:1,timeVisible:intraday,secondsVisible:false,...(intraday?{tickMarkFormatter:(t:Time)=>candleTime(t).replace(' WIB','')}: {})},rightPriceScale:{borderVisible:false},handleScroll:{vertTouchDrag:false},localization:{timeFormatter:candleTime,priceFormatter:(x:number)=>fmt(x)}})
  const series=chart.addSeries(CandlestickSeries,{upColor:'#59dec0',downColor:'#ff8b7d',wickUpColor:'#59dec0',wickDownColor:'#ff8b7d',borderVisible:false,priceLineVisible:false,lastValueVisible:false})
  series.setData(rows)
  const opts={priceLineVisible:false,lastValueVisible:false}
  const line=(k:'sma'|'ema'|'rsi',color:string)=>{
   const points=rows.flatMap(b=>b[k]==null?[]:[{time:b.time,value:b[k]}])
   if(!points.length)return
   const s=chart.addSeries(LineSeries,{...opts,color,lineWidth:2},k==='rsi'?1:0)
   s.setData(points)
   if(k==='rsi'){
    for(const price of [30,70])s.createPriceLine({price,color:'#556877',lineWidth:1,axisLabelVisible:true})
    chart.panes()[1].setHeight(80)
   }
  }
  if(sma)line('sma','#ffcb76');if(ema)line('ema','#91bcff');line('rsi','#d3adff')
  if(rows.some(b=>b.volume!=null)){
   const v=chart.addSeries(HistogramSeries,{...opts,priceScaleId:'volume',priceFormat:{type:'volume'}})
   v.priceScale().applyOptions({scaleMargins:{top:.8,bottom:0}})
   series.priceScale().applyOptions({scaleMargins:{top:.07,bottom:.24}})
   v.setData(rows.flatMap(b=>b.volume==null?[]:[{time:b.time,value:b.volume,color:b.close>=b.open?'#317764':'#974d47'}]))
  }
  chart.timeScale().fitContent()
  chart.subscribeCrosshairMove(p=>set(p.logical==null?undefined:Number(p.logical)))
  return ()=>chart.remove()
 },[rows,intraday,sma,ema,range])
 const b=rows[focus??-1]??rows.at(-1)
 return <section>
 <div className="tabs chartTabs">{['5m','1h','Daily','Weekly'].map(t=><button key={t} aria-pressed={tf===t} onClick={()=>{if(tf!==t){load(undefined);fail(false);change(t)}}}>{t}</button>)}</div>
 {intraday&&slice&&<small>{slice.source} · {slice.status} · Checked {stamp(slice.checked)}</small>}
 {(failed||offline||/stale|error|missing|unavailable/i.test(slice?.status??''))&&<p className="warn">Current bars could not be confirmed. Any candles shown are historical, not a live price.</p>}
 {b?<><div className="line"><b>{candleTime(b.time)}</b><div>{[30,90,Infinity].map(r=><button key={r} aria-pressed={range===r} onClick={()=>zoom(r)}>{r===Infinity?'All':r}</button>)}</div></div>
 <div className="ohlc">{(['open','high','low','close'] as const).map(k=><span key={k}>{k[0].toUpperCase()} <strong>{fmt(b[k])}</strong></span>)}</div>
 <div className="ohlc"><span>Volume {fmt(b.volume??null)}</span><span className="rsi">RSI14 {fmt(b.rsi,2)}</span></div>
 <div className="fields indicators"><button aria-pressed={sma} aria-label="SMA20" onClick={()=>toggleS(!sma)}>SMA20 {sma?fmt(b.sma):'+'}</button><button aria-pressed={ema} aria-label="EMA9" onClick={()=>toggleE(!ema)}>EMA9 {ema?fmt(b.ema):'+'}</button></div>
 <div id="chart" ref={el}/><small>Hold to inspect · Pinch to zoom · {intraday?'WIB · Last bar may still be forming.':tf==='Weekly'?'Week starting Monday · Built from available daily closes; edge weeks may be partial.':'Completed sessions · Exchange dates.'} Missing volume or insufficient history shows —.</small></>:<p>{intraday&&!slice&&!failed?'Loading candles…':'No candles available for this interval.'}</p>}
 </section>
}
const num=(s:string)=>/^\d*\.?\d+$/.test(s.trim().replace(',','.'))?Number(s.replace(',','.')):NaN
function Field({label,value,change,id}:{label:string,value:string,change:(s:string)=>void,id:string}){return <label>{label}<input id={id} required inputMode="decimal" autoComplete="off" value={value} onChange={e=>change(e.target.value)}/></label>}
function Sizer({q,fx,locked,send}:{q:Quote,fx?:Quote}&Actions){
 const usd=q.unit==='USD',idx=q.group==='IDX',crypto=q.group==='Crypto'
 const [form,set]=useState({capital:'',entry:stale(q)?'':String(q.price),fx:usd?String(fx&&!stale(fx)?fx.price:''):'1',fee:'',qty:'',stop:'',risk:''})
 const field=(id:keyof typeof form,label:string)=><Field {...{id,label}} value={form[id]} change={v=>set({...form,[id]:v})}/>
 const capital=num(form.capital),entry=num(form.entry),fxRate=num(form.fx),fee=num(form.fee),stop=num(form.stop),risk=num(form.risk),qty=num(form.qty)*(idx?100:1)
 const cost=entry*fxRate*(1+fee/100),loss=cost-stop*fxRate*(1-fee/100),step=idx?100:crypto?1e-8:1
 const ok=capital>0&&entry>0&&fxRate>0&&fee>=0&&fee<100&&stop>0&&stop<entry&&risk>0&&risk<=100&&Number.isFinite(cost+capital)
 const max=ok?Math.floor(Math.min(capital/cost,capital*risk/100/loss)/step)*step:0
 const allowed=ok&&qty>0&&qty*cost<=capital&&qty*loss<=capital*risk/100&&(crypto||Number.isInteger(num(form.qty)))
 return <form onSubmit={async e=>{e.preventDefault();if(allowed&&await send({op:'open',s:q.s,qty,entry,fx:fxRate,fee}))set({...form,qty:''})}}>
 <h2>Size a paper long</h2><p>Per-position limits. Check prices before saving. No orders.</p>
 <div className="fields">{field('capital','Capital cap · IDR')}{field('risk','Risk budget · %')}{field('entry','Entry · '+q.unit)}{field('stop','Stop · '+q.unit)}{field('fee','Fee + slip · % / side')}{usd&&field('fx','Entry IDR per USD')}</div>
 {usd&&<p>USD/IDR {fmt(fx?.price??null)} · {fx?.status??'Missing'} · {stamp(fx?.at??null)}</p>}
 <p>{!ok?'Enter positive prices, stop below entry, risk up to 100% and nonnegative costs.':`Maximum ${fmt(idx?max/100:max,8)} ${idx?'lots (100 shares each)':'units'} within both limits.`}</p>
 <div className="fields">{field('qty',idx?'Lots':'Quantity')}<button type="button" disabled={!max} onClick={()=>set({...form,qty:crypto?max.toFixed(8):String(idx?max/100:max)})}>Use maximum</button></div>
 <p>Entry cost <b>{rp(cost*qty)}</b> · Stop loss <b>{rp(ok?loss*qty:null)}</b><br/>Includes costs; assumes unchanged FX and a fill at the stop. Actual loss may exceed this.</p>
 {form.qty&&!allowed&&<p className="warn">Check the limits and quantity increment.</p>}<button className="primary" disabled={locked||!allowed}>Open paper long</button></form>
}
function Holding({p,locked,send}:{p:Position}&Actions){
 const [exit,setExit]=useState(''),[rate,setRate]=useState(''),usd=p.unit==='USD',fx=usd?num(rate):1
 return <article><div className="line"><b>{p.s} · {p.closed==null?'Open':'Closed'}</b><strong className={tone(p.pnl)}>{rp(p.pnl)}</strong></div>
 {p.origin&&<p>Paper #{p.id} · {p.origin.label} · {p.origin.stamp}<br/>{p.origin.title}</p>}
 <p>{fmt(p.qty,8)} × {fmt(p.entry)} {p.unit} · FX {fmt(p.fx)} · {fmt(p.fee)}% / side<br/>{stamp(p.at)}</p>
 {p.closed!=null?<small>Exit {fmt(p.exit)} · {stamp(p.closed)}</small>:<details><summary>Paper close</summary><form onSubmit={e=>{e.preventDefault();if(num(exit)>0&&fx>0)void send({op:'close',id:p.id,exit:num(exit),fx})}}><div className="fields"><Field id={'exit-'+p.id} label={'Exit · '+p.unit} value={exit} change={setExit}/>{usd&&<Field id={'rate-'+p.id} label="Exit IDR per USD" value={rate} change={setRate}/>}</div><button className="primary" disabled={locked||!(num(exit)>0&&fx>0)}>Close paper long</button></form></details>}</article>
}
async function request(path:string,options:RequestInit={}){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),path.startsWith('briefs')||path.startsWith('instrument')||path.startsWith('bars')?26000:8000)
 try{const r=await fetch('/api/'+path,{...options,credentials:'omit',cache:'no-store',redirect:'error',signal:controller.signal});const j=await r.json();if(!r.ok||j.detail)throw Error(typeof j.detail==='string'?j.detail:'Request failed');return j}finally{clearTimeout(timer)}
}
type Feed={status:string,asof:string|null,summary:string,items:{symbol?:string,title:string,detail:string,source:string,asof:string}[]}
type Settings={enabled:boolean,quietStart:number,quietEnd:number,budget:number,move:number,volume:number,correction:number,risk:number,categories:string[],targets:Record<string,number>}
function asof(value:string|null){
 const ms=Date.parse(value??'')
 return Number.isFinite(ms)?stamp(ms/1000):'—'
}
function Source({url}:{url:string}){
 try{
  const link=new URL(url)
  if(link.protocol==='https:'&&!link.username&&!link.password)return <a href={link.href} rel="noreferrer noopener" target="_blank">{link.hostname} ↗</a>
 }catch{}
 return <span>Source unavailable</span>
}
function Report({feed,title,open}:{feed?:Feed,title:string,open?:(s:string)=>void}){
 if(!feed)return <p>Report unavailable.</p>
 return <><h2>{title}</h2><small><span className={/stale|partial|unavailable/i.test(feed.status)?'warn':'up'}>{feed.status}</span> · {asof(feed.asof)}</small>
 <p className="text">{feed.summary}</p>
 {!feed.items.length&&<small>No verified items to show.</small>}
 {feed.items.map((item,i)=><article key={i}>{item.symbol&&open?<button onClick={()=>open(item.symbol!)}>{item.title} ↗</button>:<b>{item.title}</b>}<p className="text">{item.detail}</p><small>{asof(item.asof)} · <Source url={item.source}/></small></article>)}</>
}
const thresholds={move:'Price move · %',volume:'Volume · ×',correction:'Correction · %',risk:'Position risk · %'}
const groups=[['Watchlist · breakout also includes verified scanner closes','price','volume','breakout','correction'],['All open positions','risk'],['Global events','news','earnings','dividends','macro']]
function Alerts({state,send,locked}:{state:State}&Actions){
 const saved=state.settings
 const [enabled,enable]=useState(saved.enabled),[categories,choose]=useState(saved.categories)
 const [values,edit]=useState<Record<string,string>>({}),[prices,price]=useState<Record<string,string>>({})
 const value=(k:keyof Settings)=>values[k]??String(saved[k])
 const target=(s:string)=>prices[s]??String(saved.targets[s]??'')
 const targets=Object.fromEntries(state.watch.filter(s=>target(s).trim()).map(s=>[s,num(target(s))]))
 const settings:Settings={enabled,categories,targets,quietStart:num(value('quietStart')),quietEnd:num(value('quietEnd')),budget:num(value('budget')),move:num(value('move')),volume:num(value('volume')),correction:num(value('correction')),risk:num(value('risk'))}
 const integer=(v:number,max:number)=>Number.isInteger(v)&&v>=0&&v<=max
 const valid=integer(settings.quietStart,23)&&integer(settings.quietEnd,23)&&integer(settings.budget,10)&&[settings.move,settings.volume,settings.correction,settings.risk].every(v=>v>0&&v<=100)&&Object.values(targets).every(v=>Number.isFinite(v)&&v>0)
 const field=(k:keyof Settings,label:string)=><Field key={k} id={k} label={label} value={value(k)} change={v=>edit({...values,[k]:v})}/>
 return <form className="alerts" onSubmit={e=>{e.preventDefault();if(valid&&!locked)void send({op:'settings',settings})}}>
 <h2>Alert delivery</h2>
 <label className="check"><input type="checkbox" checked={enabled} onChange={e=>enable(e.target.checked)}/>Enable alerts</label>
 <div className="fields">{field('budget','Messages/day · 0–10')}</div>
 <div className="fields">{field('quietStart','Quiet from · WIB')}{field('quietEnd','Until · WIB')}</div>
 <small>Whole hours, 0–23. Equal hours turn quiet time off. A zero budget stops messages.</small>
 {groups.map(([title,...items])=><section key={title}><h2>{title}</h2><div className="fields">{items.map(k=><label className="check" key={k}><input type="checkbox" checked={categories.includes(k)} onChange={e=>choose(e.target.checked?[...categories,k]:categories.filter(x=>x!==k))}/>{k}</label>)}</div></section>)}
 <h2>Thresholds</h2><div className="fields">{(Object.keys(thresholds) as (keyof typeof thresholds)[]).map(k=>field(k,thresholds[k]))}</div>
 <small>Above zero, up to 100. Volume is a multiple, not a percentage.</small>
 <h2>Watchlist price targets</h2><p>{state.watch.length?'Clear a target to remove it. Use the quoted unit.':'Star an instrument in Markets to add a price target.'}</p>
 <div className="fields">{state.watch.map(s=><label key={s}>{s} · {state.quotes.find(q=>q.s===s)?.unit}<input inputMode="decimal" placeholder="Optional" autoComplete="off" value={target(s)} onChange={e=>price({...prices,[s]:e.target.value})}/></label>)}</div>
 {!valid&&<p className="warn">Check hours, budget and thresholds. Targets must be positive or blank.</p>}
 <button className="primary" disabled={!valid||locked}>Save alerts</button></form>
}
function Brief({state,send,locked,open,core}:{state:State,core:(s:string)=>void,open:(s:string)=>void}&Actions){
 const [page,switchTo]=useState('Latest')
 const chart=(s:string)=>state.quotes.some(q=>q.s===s)?core(s):open(s)
 return <><div className="briefTabs">{[...channels,'Intel','Scanner','Alerts'].map(name=><button key={name} aria-pressed={page===name} onClick={()=>switchTo(name)}>{name}</button>)}</div>
 {channels.includes(page)&&<Center key={page} {...{page,request,send,locked}} positions={state.positions} open={chart}/>}
 {page==='Intel'&&<Report feed={state.intel} title="Calendar & markets"/>}
 {page==='Scanner'&&<Report open={open} feed={state.scanner} title="Opportunity scanner"/>}
 {page==='Alerts'&&(state.settings?<Alerts {...{state,send,locked}}/>:<p>Settings unavailable.</p>)}</>
}
const names:Record<string,string>={
 '^JKSE':'Jakarta Composite · IHSG', 'BBCA.JK':'Bank Central Asia · BCA', 'BBRI.JK':'Bank Rakyat Indonesia · BRI',
 'BMRI.JK':'Bank Mandiri', 'TLKM.JK':'Telkom Indonesia', '^GSPC':'S&P 500', AAPL:'Apple', MSFT:'Microsoft', NVDA:'Nvidia',
 GLD:'SPDR Gold Shares · Emas', 'BTC-USD':'Bitcoin', 'ETH-USD':'Ethereum', 'IDR=X':'USD/IDR · Rupiah'
}
const normalize=(s:string)=>s.toLowerCase().replace(/[^a-z0-9]/g,'')
function App(){
 const [state,update]=useState<State>(),[offline,disconnect]=useState(false),[busy,lock]=useState(false),[message,notify]=useState('')
 const [query,search]=useState(''),[tab,go]=useState('Markets'),[filter,choose]=useState('All'),[symbol,select]=useState(''),[draft,write]=useState<Record<string,string>>({})
 const [initial,seed]=useState('')
 function open(s:string){seed(s);view('Discover')}
 const seq=useRef(0),pending=useRef(false)
 async function refresh(force=false){
  if(pending.current&&!force)return false
  const id=++seq.current;pending.current=true
  try{const data=await request('state');if(!Array.isArray(data.quotes)||!data.csrf)throw Error();if(id===seq.current){update(data);disconnect(false)}return true}
  catch{if(id===seq.current)disconnect(true);return false}finally{if(id===seq.current)pending.current=false}
 }
 useEffect(()=>{void refresh();const timer=setInterval(()=>void refresh(),4000);const resume=()=>{if(!document.hidden)void refresh(true)};document.addEventListener('visibilitychange',resume);return()=>{clearInterval(timer);document.removeEventListener('visibilitychange',resume)}},[])
 const locked=offline||busy
 async function send(body:object){
  if(!state||locked)return false
  lock(true);notify('Saving…')
  try{const j=await request('action',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF':state.csrf},body:JSON.stringify(body)});if(j.ok!==true)throw Error('Not confirmed');const fresh=await refresh(true);notify(fresh?'Saved':'Saved · awaiting refresh');return true}
  catch(e){notify('Check saved changes before retrying: '+(e instanceof Error?e.message:'Not confirmed'));void refresh(true);return false}finally{lock(false)}
 }
 const quotes=state?.quotes??[],q=quotes.find(x=>x.s===symbol)??quotes[0],watched=(x:Quote)=>!!state?.watch.includes(x.s)
 const list=quotes.filter(x=>query.trim()?normalize([x.s,x.name,names[x.s],x.group,x.s==='TLKM.JK'?'Telekomunikasi Indonesia':''].join(' ')).includes(normalize(query)):filter==='All'||filter==='Watchlist'&&watched(x)||filter===x.group)
 function view(t:string){go(t);notify('');window.scrollTo(0,0)}
 function star(x:Quote){return <button className="star" aria-label={'Watch '+x.s} aria-pressed={watched(x)} disabled={locked} onClick={()=>send({op:'watch',s:x.s,on:!watched(x)})}>{watched(x)?'★':'☆'}</button>}
 const status=(x:Quote)=><span className={offline||stale(x)||x.status==='Delayed'?'warn':x.status==='Recent'?'up':''}>{offline?'Stale':x.status}</span>
 const withheld=offline||!q||stale(q)||q.signal==='Withheld'
 return <><header><div className="line"><h1>Trading Desk</h1><small className={offline?'warn':''}>{offline?'Disconnected · Stale':state?'Synced · '+stamp(state.now):'Connecting…'}</small></div>
 {message&&<button role="status" className="notice" onClick={()=>notify('')}>{message} ×</button>}</header>
 <main>{!state?<p>{offline?'No connection. Retrying…':'Loading markets…'}</p>:<>
 {tab==='Markets'&&<><button className="primary" onClick={()=>open('')}>Explore all markets & lists ↗</button><input className="search" type="search" aria-label="Search dashboard instruments" placeholder="Search by ticker, name or alias" value={query} onChange={e=>{search(e.target.value);choose('All')}}/><div className="tabs">{['All','Watchlist',...new Set(quotes.map(x=>x.group))].map(t=><button key={t} aria-pressed={filter===t} onClick={()=>{search('');choose(t)}}>{t}</button>)}</div>
 <small>Last quote · Returns from completed daily closes</small><div className="row head"><span>Instrument</span><span>Last</span><span>Local</span><span>IDR</span></div>
 {list.map(x=><div className="asset" key={x.s}>{star(x)}<button className="row" data-symbol={x.s} onClick={()=>{select(x.s);view('Chart')}}><span><b>{x.s}</b><small>{names[x.s]||x.name}</small></span><span>{fmt(x.price)}<small>{x.unit} · {status(x)}</small></span><Return v={x.local}/><Return v={x.idr}/></button></div>)}
 {!list.length&&<p>{query.trim()?'Not in this dashboard. Explore all markets above.':filter==='Watchlist'?'Tap a star in All to start your watchlist.':'No quotes available.'}</p>}
 <p>Updates every 4s while open. BTC and ETH checked every 10s; Yahoo every 3 min, subject to provider delays. Hours are estimates, not a holiday calendar. GLD is a gold ETF, not Antam. Tap for source times.</p></>}
   {tab==='Discover'&&<><Discover {...{initial,request,send,locked,Chart}}/><p>Copyright (с) 2025 TradingView, Inc. · <a href="https://www.tradingview.com/" rel="noreferrer" target="_blank">TradingView Lightweight Charts™</a></p></>}
  {tab==='Brief'&&<Brief {...{state,locked,send,open}} core={s=>{select(s);view('Chart')}}/>}
 {(tab==='Chart'||tab==='Paper'||tab==='Journal')&&<div className="picker"><select aria-label="Instrument" value={q?.s??''} onChange={e=>select(e.target.value)}>{quotes.map(x=><option key={x.s} value={x.s}>{x.s} · {x.name}</option>)}</select>{q&&star(q)}</div>}
 {q&&(tab==='Chart'||tab==='Paper')&&<><div className="line"><strong className="price">{fmt(q.price)} <small>{q.unit}</small></strong>{status(q)}</div><small>Quote {stamp(q.at)} · {/^https?:\/\//i.test(q.url)?<a target="_blank" rel="noreferrer noopener" href={q.url}>{q.source} ↗</a>:q.source}<br/>Collected {stamp(q.checked)}</small></>}
 {tab==='Chart'&&q&&<><p>Close {q.day??'—'} · Local <Return v={q.local}/> · IDR <Return v={q.idr}/></p><small>{q.group==='Crypto'?'10s checks':'3 min checks · provider delay varies'} · {q.at?`Quote age ${Math.max(0,Math.round((state.now-q.at)/(state.now-q.at>=3600?3600:1)))}${state.now-q.at>=3600?'h':'s'}`:'Awaiting source'}</small>{(offline||stale(q))&&<p className="warn">{offline?'Desk disconnected.':q.price==null?'No price from the provider.':'The quote is too old or a provider check failed.'} Sync time is not quote time. Levels are hidden until reliable data returns.</p>}<Chart key={q.s} q={q} offline={offline}/>
 <article><h2>{withheld?'Withheld':q.signal}</h2>{!withheld&&['Watch','Wait'].includes(q.signal)&&<div className="line"><b>Trigger {fmt(q.trigger)}</b><b>Invalid {fmt(q.invalid)}</b></div>}<p>{offline||stale(q)?'No reliable current quote. Levels are hidden.':q.reason}</p><small>Watch means review the setup, not buy. Wait means conditions are unmet. Invalidation cancels the setup. Context is reference only.</small></article>
 <div className="fields"><button onClick={()=>view('Paper')}>Paper sizing</button><button onClick={()=>view('Journal')}>Add note</button></div><p>Copyright (с) 2025 TradingView, Inc. · Charts by <a href="https://www.tradingview.com/" rel="noreferrer" target="_blank">TradingView Lightweight Charts™</a></p></>}
 {tab==='Paper'&&<>{q&&!q.s.startsWith('^')&&q.s!=='IDR=X'&&q.unit!=='points'?<Sizer key={q.s} {...{q,send,locked}} fx={quotes.find(x=>x.s==='IDR=X')}/>:<p>Reference only. Choose a tradable instrument to size a paper long.</p>}
 <h2>All paper positions</h2><p>IDR P&L · Open values are estimates based on available marks and may be delayed or stale.</p>{!state.positions.length&&<small>No paper positions.</small>}{state.positions.map(p=><Holding key={p.id} {...{p,send,locked}}/>)}</>}
 {tab==='Journal'&&<>{q&&<form onSubmit={async e=>{e.preventDefault();if(await send({op:'note',s:q.s,text:draft[q.s].trim()}))write(d=>({...d,[q.s]:''}))}}><label>Private note · {q.s}<textarea id="note" disabled={busy} rows={4} value={draft[q.s]??''} onChange={e=>write({...draft,[q.s]:e.target.value})}/></label><button className="primary" disabled={locked||!draft[q.s]?.trim()}>Save note</button></form>}<h2>All notes</h2>{!state.notes.length&&<small>No notes yet.</small>}{state.notes.map(n=><article key={n.id}><div className="line"><b>{n.s}</b><small>{stamp(n.at)}</small></div><p className="text">{n.text}</p></article>)}</>}
 </>}</main><nav>{['Markets','Chart','Brief','Paper','Journal'].map((t,i)=><button key={t} aria-pressed={t===tab} onClick={()=>view(t)}><svg viewBox="0 0 24 24" aria-hidden="true"><path d={['M3 5h18M3 12h12M3 19h16','M5 3v18M3 8h4v7H3zM13 2v17M11 5h4v7h-4zM20 7v15M18 12h4v6h-4z','M4 3h16v18H4zM8 8h8M8 12h8M8 16h5','M3 6h18v14H3zM8 6V3h8v3M3 12h18M12 11v3','M4 4h10M4 4v17h16V11M9 16l1-4L19 3l3 3-9 9z'][i]}/></svg>{t}</button>)}</nav></>
}
createRoot(document.getElementById('root')!).render(<App/>)
