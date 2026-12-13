"""Pure snapshot-to-message rules. Caller serializes and persists the ledger."""
import datetime as dt
import hashlib
import math
import re
import unicodedata

from market import SYMS, due

WIB = dt.timezone(dt.timedelta(hours=7))
EVENTS = ('news', 'earnings', 'dividends', 'macro')
CATEGORIES = ('price', 'volume', 'breakout', 'correction', *EVENTS, 'risk')
DEFAULTS = dict(enabled=True, quietStart=22, quietEnd=7, budget=4, move=3,
                volume=2, correction=5, risk=3, categories=list(CATEGORIES), targets={})


def _positive(x):
    return type(x) in (int, float) and 0 < x < math.inf


def validate(settings):
    if type(settings) is not dict or settings.keys() != DEFAULTS.keys():
        raise ValueError('Expected all alert settings and no extra fields.')
    if type(settings['enabled']) is not bool:
        raise ValueError('Expected an enabled switch.')
    for key, limit in [('quietStart', 23), ('quietEnd', 23), ('budget', 10)]:
        if type(settings[key]) is not int or not 0 <= settings[key] <= limit:
            raise ValueError('Invalid ' + key)
    for key in ('move', 'volume', 'correction', 'risk'):
        if not _positive(settings[key]) or settings[key] > 100:
            raise ValueError('Invalid ' + key)
    cats = settings['categories']
    if (type(cats) is not list or any(c not in CATEGORIES for c in cats)
            or len(set(cats)) != len(cats)):
        raise ValueError('Invalid categories.')
    targets = settings['targets']
    if type(targets) is not dict or any(s not in SYMS or not _positive(p)
                                        for s, p in targets.items()):
        raise ValueError('Invalid price targets.')
    return settings

def _fresh(stamp, now, age):
    return _positive(stamp) and 0 <= now - stamp <= age


def _usable(q, now):
    s = q.get('s')
    return (s in SYMS and q.get('status') in ('Recent', 'Delayed')
            and _positive(q.get('price')) and not q.get('failed')
            and _fresh(q.get('at'), now, 60 if SYMS[s] == 'Crypto' else 2700))


def _watch(q, now, cfg, book, offer):
    s, price = q['s'], q['price']
    prev = book['prices'].get(s)
    if prev and q['at'] < prev[0]:
        return
    book['prices'][s] = [q['at'], price]
    target = cfg['targets'].get(s)
    if target and prev and _fresh(prev[0], now, 3600) and prev[0] < q['at']:
        old = prev[1]
        if old < target <= price or old > target >= price:
            direction = 'up' if price > old else 'down'
            offer('price', 'target:'+s, f'{s} crossed target {target:g} {direction}')
    _volume(s, q.get('intraday') or {}, now, cfg, offer)
    bars = q.get('bars')
    if not bars or q.get('historyFailed') or bars[-1]['time'] != due(SYMS[s], now):
        return
    close = bars[-1]['close']
    if _positive(close):
        change = 100 * (price - close) / close
        for sign in (1, -1):
            offer('price', f'move:{s}:{sign}', f'{s} {change:+.1f}% vs last close',
                  sign * change >= cfg['move'])

    if len(bars) >= 20 and all(isinstance(b, dict) for b in bars[-20:]):
        window = bars[-20:]
        dates = [dt.date.fromisoformat(b['time']) for b in window]
        gap = 1 if SYMS[s] == 'Crypto' else 4
        highs = [b.get('high') for b in window]
        if all(map(_positive, highs)) and all(0 < (b-a).days <= gap for a,b in zip(dates,dates[1:])):
            peak = max(highs)
            drop = 100 * (peak-price) / peak
            offer('breakout', 'high:'+s, f'{s} breakout above 20-day high {peak:g}', price > peak)
            offer('correction', 'drop:'+s, f'{s} correction {drop:.1f}% from 20-day high',
                  drop >= cfg['correction'])


def _volume(s, feed, now, cfg, offer):
    # Times mark candle opens; never use a still-forming candle as the numerator.
    if feed.get('status') not in ('ok', 'partial','Recent','Delayed') or not _fresh(feed.get('checked'), now, 900):
        return
    bars = [b for b in feed.get('bars', []) if _positive(b.get('time')) and b['time']+300 <= now][-21:]
    if len(bars) < 6 or now-bars[-1]['time'] > 1200:
        return
    if any(b['time']-a['time'] != 300 for a,b in zip(bars,bars[1:])):
        return
    volumes = [b.get('volume') for b in bars]
    if not all(map(_positive, volumes)):
        return
    ratio = volumes[-1] * (len(bars)-1) / sum(volumes[:-1])
    offer('volume', 'volume:'+s, f'{s} 5m volume {ratio:.1f}x recent average', ratio >= cfg['volume'])


def _risk(positions, quotes, cfg, offer):
    # Snapshot P&L already includes FX and both fees. Report only the worst return per symbol.
    held = {p.get('s') for p in positions if not p.get('closed')}
    for s in set(SYMS).union(p['s'] for p in positions if p.get('closed')) - held:
        offer('risk', 'risk:'+s, '', False)
    worst = {}
    for p in positions:
        s = p.get('s')
        if p.get('closed') or s not in quotes or not _positive(p.get('entry')):
            continue
        if s not in SYMS and ('pnl' not in p or (p.get('fx') != 1 and 'IDR=X' not in quotes)):
            continue
        if 'pnl' in p:
            if (type(p['pnl']) not in (int,float) or not math.isfinite(p['pnl'])
                    or not _positive(p.get('qty')) or not _positive(p.get('fx'))):
                continue
            cost = p['qty'] * p['entry'] * p['fx'] * (1 + p.get('fee',0)/100)
            change = 100 * p['pnl'] / cost
        else:
            change = 100 * (quotes[s]['price'] - p['entry']) / p['entry']
        worst[s] = min(change, worst.get(s, change))
    for s, change in sorted(worst.items(), key=lambda pair: pair[1]):
        offer('risk', 'risk:'+s, f'Paper risk: {s} {change:.1f}%', change <= -cfg['risk'])


def _stamp(value):
    if _positive(value):
        return value
    if isinstance(value, str):
        try:
            t = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
            if t.tzinfo is not None:
                return t.timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return 0


def _headline(raw):
    # Render one plain-text headline only. Never interpolate source, detail, ID or URL.
    if not isinstance(raw, str):
        return ''
    text = unicodedata.normalize('NFKC', raw[:512]).splitlines()
    if not text:
        return ''
    line = ''.join(c for c in text[0] if not unicodedata.category(c).startswith('C'))
    line = re.split(r'(?i)\bmedia\s*:|\b\w+://|www\.|\b(?:file|data|javascript|mailto):',line)[0]
    line = re.sub(r'\S*(?:[a-zA-Z0-9]\.[a-zA-Z]|\d+\.\d+\.\d+|[/@\\])\S*', ' ', line)
    line = re.sub(r'(?<!\d)\.|\.(?!\d)', ' ', line)
    return ' '.join(''.join(c if c.isalnum() or c in '.,%+−-' else ' ' for c in line).split())[:96]


def _events(name, feed, now, seen, offer):
    if (not isinstance(feed, dict) or feed.get('status') not in ('ok', 'partial')
            or not _fresh(_stamp(feed.get('asof')), now, 3600)):
        return
    for e in feed.get('alerts') or []:
        if (not isinstance(e, dict) or e.get('stale') or e.get('verified') is False
                or e.get('status') in ('stale', 'unavailable', 'invalid', 'missing')):
            continue
        category = e.get('category') or 'news'
        uid = e.get('id')
        if (category not in EVENTS+('breakout',) or not isinstance(uid, str) or not uid.strip()
                or not _fresh(_stamp(e.get('asof')), now, 5400 if name=='scanner' and category=='breakout' else 900)
                or _stamp(e.get('expires')) <= now):
            continue
        title = _headline(e.get('title'))
        if not title:
            continue
        keys = [hashlib.sha256(v.encode('utf8','replace')).hexdigest()
                for v in (name+':id:'+uid, 'title:'+title.casefold())]
        duplicate = any(k in seen for k in keys)
        seen.update(dict.fromkeys(keys, now))
        if not duplicate:
            offer(category, 'event:'+keys[0], f'{category.title()}: {title}')


def evaluate(state, now, ledger):
    """Consume even muted observations so quiet hours never create a backlog."""
    try:
        cfg = validate(state['settings'])
        local = dt.datetime.fromtimestamp(now, WIB)
        day = local.date().isoformat()
        if now < ledger.get('checked', 0):
            return ''
        start, end = cfg['quietStart'], cfg['quietEnd']
        quiet = (local.hour - start) % 24 < (end - start) % 24
        count = ledger.get('count', 0) if day == ledger.get('day') else 0
        muted = quiet or not cfg['enabled'] or count >= cfg['budget']
        book = dict(day=day, count=count, checked=now)
        for key in ('active', 'sent', 'seen'):
            book[key] = {k:v for k,v in ledger.get(key, {}).items() if _fresh(v, now, 172800)}
        watch = set(state.get('watch', []))
        book['prices'] = {s:v for s,v in ledger.get('prices', {}).items() if s in watch}
        lines = []

        def offer(category, key, text, active=None):
            # Levels rearm on recovery; discrete crossings only need a cooldown.
            if active is not None:
                was_active = book['active'].pop(key, None)
                if not active:
                    return
                book['active'][key] = now
                if was_active is not None:
                    return
            if muted or category not in cfg['categories'] or now-book['sent'].get(key, -3600) < 3600:
                return
            book['sent'][key] = now
            lines.append(text)

        quotes = {q['s']:q for q in state.get('quotes', []) if _usable(q, now)}
        import research
        book['research']={}
        for q in state.get('targets',[]):
            s=q['s']
            if s in ledger.get('research',{}):book['research'][s]=ledger['research'][s]
            text=research.cross(q,book['research'],now)
            if text:offer('price','research-target:'+s,text)
        risk_quotes=quotes.copy()
        for q in state.get('riskMarks', []):
            if (q['s'] not in SYMS and q.get('status') in ('Recent','Delayed')
                    and _positive(q.get('price')) and not q.get('failed')
                    and _fresh(q.get('at'), now, 300 if q.get('group')=='Crypto' else 2700)):
                risk_quotes[q['s']]=q
        _risk(state.get('positions', []), risk_quotes, cfg, offer)
        for s in sorted(watch.intersection(quotes)):
            _watch(quotes[s], now, cfg, book, offer)
        for name in ('intel', 'scanner'):
            _events(name, state.get(name), now, book['seen'], offer)
        if lines:
            book['count'] += 1
        ledger.update(book)
        if not lines:
            return ''
        tail = f'\nPlus {len(lines)-6} more in Trading Desk.' if len(lines)>6 else ''
        return 'Trading Desk · ' + local.strftime('%H:%M WIB') + '\n' + '\n'.join(lines[:6]) + tail
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, ArithmeticError, OSError):
        return ''
