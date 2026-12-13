import * as React from 'react'

// Load discover.css alongside the host stylesheet.
type Props = {
  initial: string
  request: (path: string) => Promise<any>
  send: (data: any) => Promise<any>
  locked: boolean
  Chart: any
}
type N = number | null
type Stamp = string | number | null
type Row = {
  s: string; name: string; group: string; unit: string; sector: string | null
  turnover: N; pe: N; growth: N; rsi: N; price: N; asof: Stamp; source: string
}
type Results = { rows: Row[]; total: number; asof: Stamp; stale:boolean; lists: string[]; groups: string[] }
type Detail = Pick<Row, 's'|'name'|'group'|'unit'|'price'|'source'> & {
  status: string; at: N; meta: Row; thesis: string; lists: string[]; target: N
}
const empty = {q:'', group:'', sector:'', turnover:'', pe:'', growth:'', rsi:'', list:''}
const fmt = (n: N, suffix = '') => n == null || !Number.isFinite(n) ? '—' :
  n.toLocaleString('en-US', {maximumFractionDigits: 8}) + suffix
function stamp(t: Stamp) {
  if (!t) return '—'
  return new Date(typeof t === 'number' ? t * 1000 : t).toLocaleString('en-GB', {
    timeZone:'Asia/Jakarta', day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'
  }) + ' WIB'
}

export default function Discover(props: Props) {
  const {initial, request} = props
  const [symbol, select] = React.useState(initial.trim())
  const [filters, set] = React.useState(empty)
  const [result, update] = React.useState<Results>()
  const [state, status] = React.useState('Searching…')
  const [revision, retry] = React.useReducer(n => n + 1, 0)
  const api = React.useRef(request)
  React.useEffect(() => { api.current = request }, [request])
  React.useEffect(() => { select(initial.trim()) }, [initial])
  React.useEffect(() => {
    if (symbol) return
    let active = true
    status('Searching…')
    const timer = setTimeout(async () => {
      const params = new URLSearchParams()
      for (const [key, value] of Object.entries(filters)) if (value.trim()) params.set(key, value.trim())
      try {
        const data = await api.current('discover?' + params)
        if (active) { update(data); status('') }
      } catch { if (active) status('Search unavailable.') }
    }, 220)
    return () => { active = false; clearTimeout(timer) }
  }, [symbol, filters, revision])

  function field(key: keyof typeof empty, label: string, options?: string[]) {
    const attrs = {value:filters[key], onChange:(e: React.ChangeEvent<HTMLInputElement|HTMLSelectElement>) =>
      set({...filters, [key]:e.target.value})}
    return <label>{label}{options ? <select {...attrs}><option value="">All</option>
      {[...new Set([...options, filters[key]])].filter(Boolean).map(v => <option key={v}>{v}</option>)}
    </select> : <input {...attrs} type={key === 'sector' ? 'text' : 'number'} step="any"
      min={key === 'rsi' || key === 'turnover' ? 0 : undefined} max={key === 'rsi' ? 100 : undefined}/>}
    </label>
  }
  const count = Object.entries(filters).filter(([k,v]) => k !== 'q' && v.trim()).length
  return <section className="discover" aria-label="Discover">
    {symbol ? <Instrument key={symbol} {...props} s={symbol} back={() => select('')}/> : <>
      <h2>Discover</h2>
      <div className="dc-line"><input type="search" aria-label="Ticker or name" placeholder="Ticker or company name"
        value={filters.q} onChange={e => set({...filters,q:e.target.value})}/>
        <button type="button" onClick={() => set(empty)}>Reset</button></div>
      <details><summary>Filters{count ? ` · ${count} active` : ''}</summary>
        <div className="dc-grid">
          {field('group','Group',result?.groups ?? [])}{field('sector','Sector')}
          {field('list','Named list',result?.lists ?? [])}{field('pe','Max P/E')}
          {field('growth','Min growth (%)')}{field('rsi','Min RSI (0–100)')}
        </div>
        {field('turnover','Min traded value (quote units)')}
      </details>
      <p role="status">{state || (result && `${result.rows.length} of ${result.total} · ${stamp(result.asof)}`)}</p>
      <small>{result?.stale?'Directory overdue. Metrics withheld.':'Daily directory · prices may be delayed. Growth = trailing revenue YoY. Traded value ≈ close × volume.'}</small>
      {state === 'Search unavailable.' && <button type="button" onClick={retry}>Retry</button>}
      {!state && result && (result.rows.length ? result.rows.map(r =>
        <button type="button" className="dc-row" key={r.s} onClick={() => select(r.s)}>
          <span><strong>{r.s}</strong><small>{r.name}</small><small>{[r.group,r.sector].filter(Boolean).join(' · ')}</small></span>
          <span>{fmt(r.price)} {r.unit}<small>P/E {fmt(r.pe)} · RSI {fmt(r.rsi)}</small></span>
        </button>) : <p>No matches. Try fewer filters.</p>)}
    </>}
  </section>
}

function Instrument({s, back, request, send, Chart, locked}: Props & {s:string; back:()=>void}) {
  const [detail, setDetail] = React.useState<Detail>()
  const [error, setError] = React.useState(false)
  const [revision, retry] = React.useReducer(n => n + 1, 0)
  const api = React.useRef(request)
  React.useEffect(() => { api.current = request }, [request])
  React.useEffect(() => {
    let active = true
    setError(false)
    api.current('instrument?' + new URLSearchParams({s})).then(data => {
      if (active) setDetail(data)
    }).catch(() => { if (active) setError(true) })
    const timer = setTimeout(() => {if (!document.hidden) retry()},60000)
    function resume(){if (!document.hidden) retry()}
    document.addEventListener('visibilitychange',resume)
    return () => { active = false; clearTimeout(timer); document.removeEventListener('visibilitychange',resume) }
  }, [s, revision])
  const [pending, saving] = React.useState('')
  const [notice, notify] = React.useState('')
  const disabled = locked || !!pending
  async function submit(event: React.FormEvent<HTMLFormElement>, op: 'research' | 'open') {
    event.preventDefault()
    if (disabled || !detail) return
    const form = event.currentTarget
    const data = new FormData(form)
    const value = (key: string) => String(data.get(key) ?? '').trim()
    const target = value('target') ? Number(value('target')) : null
    if (target !== null && !(target > 0 && Number.isFinite(target))) {
      notify('Enter a positive target or leave it blank.')
      return
    }
    const qty = Number(value('qty')), entry = Number(value('entry'))
    const fx = Number(value('fx')), fee = Number(value('fee'))
    if (op === 'open' && !(qty > 0 && entry > 0 && fx > 0 && fee >= 0 && fee < 100 && Number.isFinite(qty * entry * fx))) {
      notify('Use positive quantity, entry and FX, and a fee below 100%.')
      return
    }
    const body = op === 'open' ? {op, s:detail.s, qty, entry, fx, fee} :
      {op, s:detail.s, thesis:value('thesis'), target,
      lists:[...new Set(value('lists').split(',').map(v => v.trim()).filter(Boolean))]}
    saving(op)
    notify('Saving…')
    try {
      const result = await send(body)
      if (result === false || result?.ok === false) throw Error()
      if (op === 'open') (form.elements.namedItem('qty') as HTMLInputElement).value = ''
      notify(op === 'open' ? 'Paper long opened.' : 'Research saved.')
      retry()
    } catch {
      notify('Save not confirmed. Check your changes before retrying.')
    } finally { saving('') }
  }
  const m = detail?.meta
  return <>
    <button type="button" disabled={!!pending} onClick={back}>← Results</button>
    {error ? <p role="alert">Quote unavailable. <button type="button" onClick={retry}>Retry</button></p> :
      !detail && <p role="status">Loading {s}…</p>}
    {detail && m && <>
      <div className="dc-line"><h2>{detail.s}</h2><strong>{fmt(detail.price)} {detail.unit}</strong></div>
      <div>{detail.name}</div><small>{[m.group,m.sector].filter(Boolean).join(' · ')}</small>
      <p>{error?'Stale':detail.status} · {detail.source || m.source} · {stamp(detail.at)}</p>
      <Chart q={detail} offline={locked||error}/>
      <dl className="dc-grid">
        <div><dt>Traded value · {m.unit}</dt><dd>{fmt(m.turnover)}</dd></div>
        <div><dt>P/E</dt><dd>{fmt(m.pe)}</dd></div>
        <div><dt>Growth</dt><dd>{fmt(m.growth,'%')}</dd></div>
        <div><dt>RSI</dt><dd>{fmt(m.rsi)}</dd></div>
      </dl>
      <small>Market data · {stamp(m.asof)} · {m.source}</small>
      <form onSubmit={e => submit(e,'research')}>
        <h2>Research</h2>
        <fieldset disabled={disabled}>
          <label>Thesis<textarea name="thesis" rows={4} defaultValue={detail.thesis}/></label>
          <label>Named lists (comma-separated)<input name="lists" defaultValue={detail.lists.join(', ')}/></label>
          <label>Price target · {detail.unit}<input name="target" type="number" step="any" min="0"
            inputMode="decimal" defaultValue={detail.target ?? ''}/></label>
          <button type="submit">Save research</button>
        </fieldset>
      </form>
      {['US','IDX','ETF','Crypto'].includes(detail.group) && ['USD','IDR'].includes(detail.unit) && <form onSubmit={e => submit(e,'open')}>
        <h2>Paper entry</h2>
        <p>Simulation only. No orders are placed.</p>
        <fieldset disabled={disabled}>
          <div className="dc-grid">
            <label>Quantity{detail.group === 'IDX' ? ' (shares, not lots)' : ''}
              <input name="qty" required type="number" inputMode="decimal" min="0"
                step={detail.group === 'Crypto' ? 'any' : detail.group === 'IDX' ? 100 : 1}/></label>
            <label>Entry · {detail.unit}<input name="entry" required type="number" min="0" step="any"
              inputMode="decimal" defaultValue={['Stale','Missing'].includes(detail.status) ? '' : detail.price ?? ''}/></label>
            <label>FX · IDR per {detail.unit}<input name="fx" required type="number" min="0" step="any"
              inputMode="decimal" readOnly={detail.unit === 'IDR'} defaultValue={detail.unit === 'IDR' ? 1 : ''}/></label>
            <label>Fee (% per side)<input name="fee" required type="number" min="0" step="any"
              inputMode="decimal"/></label>
          </div>
          <button type="submit">Open paper long</button>
        </fieldset>
      </form>}
      <p role="status">{notice}</p>
    </>}
  </>
}
