import {useState,useEffect} from 'react'

export const channels=['Latest','Morning','IDX Midday','IDX Close','US Prep','Weekly','History']
type Header={key:string,label:string,stamp:string,date:string}
type Result={status:string,day?:string,close?:number,change?:number}
type Row={s:string,text:string,title?:string,url:string,result?:Result}
type Edition=Header & {quotes:Row[],ideas:Row[],news:Row[],notes:string[],at:number,sha:string}
type Request=(path:string)=>Promise<any>
type Props={page:string,request:Request,open:(s:string)=>void,locked:boolean,send:(data:object)=>Promise<boolean>,positions:{id:number,s:string,at:number,origin?:{key:string,item:number}}[]}

function Outcome({value}:{value:Result}){
 return <small className={value.status==='Completed'?(Number(value.change)<0?'down':'up'):'warn'}>{value.day} · {value.status}{value.close!=null?` close ${value.close.toLocaleString('en-US',{maximumFractionDigits:8})} · ${value.change}%`:''}</small>
}
function Check({path,request}:{path:string,request:Request}){
 const [result,show]=useState<Result>(),[busy,wait]=useState(false)
 return <div>{result&&<Outcome value={result}/>}<button disabled={busy} onClick={async()=>{
  wait(true);try{show(await request(path))}catch{show({status:'Unavailable'})}finally{wait(false)}
 }}>{busy?'Checking…':result?'Recheck close':'Check later close'}</button></div>
}
function Link({row}:{row:Row}){
 return row.url?.startsWith('https://')?<a href={row.url} rel="noopener noreferrer" target="_blank">Source ↗</a>:null
}
export default function Center({page,request,open,locked,send,positions}:Props){
 const [date,search]=useState(''),[chosen,select]=useState(''),[index,list]=useState<Header[]>(),[edition,read]=useState<Edition>(),[error,fail]=useState(false)
 const history=page==='History'
 useEffect(()=>{
  let active=true,busy=false
  async function sync(){
   if(busy||document.hidden)return
   busy=true
   try{
    const all:Header[]=await request('briefs')
    if(!active)return
    list(all)
    const target=all.find(r=>history?r.key===chosen:page==='Latest'||page===r.label)
    const data=target?await request('briefs?key='+encodeURIComponent(target.key)):undefined
    if(active){read(data);fail(false)}
   }catch{if(active)fail(true)}finally{busy=false}
  }
  void sync();const timer=setInterval(sync,30000);document.addEventListener('visibilitychange',sync)
  return()=>{active=false;clearInterval(timer);document.removeEventListener('visibilitychange',sync)}
 },[page,chosen,request,history])
 const filtered=index?.filter(x=>!date||x.date===date)
 const r=edition
 return <section className="edition">
 {error&&<p role="alert" className="warn">Archive refresh failed. Any visible data is cached.</p>}
 {history&&<><label>Publication date · WIB<input type="date" value={date} onChange={e=>{search(e.target.value);select('');read(undefined)}}/></label>
 <button onClick={()=>{search('');select('');read(undefined)}}>All dates</button>
 {filtered?.map(x=><button className="editionRow" key={x.key} aria-pressed={x.key===chosen} onClick={()=>{read(undefined);select(x.key===chosen?'':x.key)}}>{x.label} · {x.stamp}</button>)}
 {!filtered?.length&&index&&<p>No matching reports.</p>}</>}
 {!error&&!index&&<p>Loading archive…</p>}
 {!r&&index&&!history&&!error&&<p>No complete report for this edition.</p>}
 {r&&<div key={r.key}>
 <h2>{r.label}</h2><strong>{r.stamp}</strong>
 <p>Frozen at publication · tap a ticker for the current chart. Later changes compare the printed price with the first scheduled close after publication, not a fill or P&L.</p>
 <details><summary>Timing & source</summary><p>Session dates are local to the exchange. Weekday estimates exclude weekends, not holidays or early closes. Crypto and FX use UTC days. Pending includes the reporting buffer. Missing means no matching bar or unsupported market. Prices may differ by venue. No automatic trigger evaluation.</p><small>Attachment SHA-256 · {r.sha}</small></details>
 <h3>Published quotes · {r.quotes.length}</h3>
 {r.quotes.map(q=><article key={q.s}><button onClick={()=>open(q.s)}>{q.s} ↗</button> <Link row={q}/><p>{q.text}</p>{q.result&&<Outcome value={q.result}/>}</article>)}
 <h3>Research · {r.ideas.length}</h3>
 <p>Labels are historical. Watch ideas are not confirmed triggers. To link an existing paper trade, choose its ID below the idea. This never opens a trade.</p>
 {r.ideas.map((q,i)=><article key={i}>{q.s?<button onClick={()=>open(q.s)}>{q.s} ↗</button>:null} <Link row={q}/><h4>{q.title}</h4><p>{q.text}</p>
 {q.result?<Outcome value={q.result}/>:q.s?<Check request={request} path={'briefs?key='+encodeURIComponent(r.key)+'&item='+i}/>:<small>No verified symbol</small>}
 {positions.filter(p=>p.s===q.s&&p.at>=r.at).map(p=>p.origin?p.origin.key===r.key&&p.origin.item===i?<p key={p.id}>Linked · Paper #{p.id}</p>:null:<button key={p.id} disabled={locked} onClick={()=>send({op:'link',id:p.id,key:r.key,item:i})}>Link paper #{p.id}</button>)}
 </article>)}
 <h3>Report notes</h3>{r.notes.map((n,i)=><p key={i}>{n}</p>)}
 <details><summary>Published intelligence · {r.news.length}</summary>{r.news.map((n,i)=><article key={i}><b>{n.title}</b><p>{n.text}</p><Link row={n}/></article>)}</details>
 </div>}
 </section>
}
