"""Stateless public feeds for the desk. No retries outside the listed backups."""
import datetime as dt
import json
import math
import subprocess
import time
from urllib.parse import quote
from zoneinfo import ZoneInfo

import market

_ERRORS = (ValueError, KeyError, TypeError, IndexError, OverflowError, OSError,
           subprocess.SubprocessError)
_PAIRS = {'BTC-USD': ('XBTUSD', 'XXBTZUSD', 'bitcoin'),
          'ETH-USD': ('ETHUSD', 'XETHZUSD', 'ethereum')}
_CB = 'https://api.exchange.coinbase.com/products/'
_KR = 'https://api.kraken.com/0/public/'


def _get(url):
    raw = subprocess.check_output([
        '/usr/bin/curl', '-q', '-fsS', '--proto', '=https', '--max-time', '4',
        '--connect-timeout', '2', '--max-filesize', '1000000', '-A', 'Mozilla/5.0', url
    ], stderr=subprocess.DEVNULL, timeout=5)
    return json.loads(raw)


def _quote(s, price, at, source, url):
    now = int(time.time())
    result = dict(price=price, at=at, checked=now, source=source, url=url)
    if (not market.valid(price) or type(at) != int or not 0 < at <= now+15
            or market.quality(market.SYMS[s], result, now) in ('Missing', 'Stale')):
        raise ValueError('invalid or stale quote')
    g = market.SYMS[s]
    if g in ('US', 'Gold', 'IDX') and not market.active(g, now):
        # market.due deliberately lags the close for history settlement;
        # that must not let yesterday's quote pass as today's close.
        last_close = max(_sessions(g, now, 3600, {}).values())
        if at < last_close-2700:
            raise ValueError('old closed-session quote')
    return result


def ticker(s):
    pair, key, slug = _PAIRS[s]
    try:
        row = _get(_CB+s+'/ticker')
        stamp = dt.datetime.fromisoformat(row['time'][:19]+'+00:00')
        if not row['time'].endswith('Z'):
            raise ValueError('not UTC')
        return _quote(s, float(row['price']), int(stamp.timestamp()), 'Coinbase',
                      'https://www.coinbase.com/price/'+slug)
    except _ERRORS:
        data = _get(_KR+'Trades?pair='+pair+'&count=1')
        if data['error']:
            raise ValueError('Kraken trade unavailable')
        trade = data['result'][key][-1]
        return _quote(s, float(trade[0]), int(trade[2]), 'Kraken',
                      'https://www.kraken.com/prices/'+slug)


def _chart(s, tf, host):
    g = market.SYMS[s]
    span = {'1d': '3mo', '5m': '5d', '1h': '1mo'}[tf]
    url = f'https://{host}.finance.yahoo.com/v8/finance/chart/{quote(s)}?interval={tf}&range={span}'
    data = _get(url)['chart']['result'][0]
    meta = data['meta']
    if (meta['symbol'] != s or meta['dataGranularity'] != tf or
            meta['currency'] != ('IDR' if g in ('IDX', 'FX') else 'USD')):
        raise ValueError('unexpected Yahoo metadata')
    return data


def _bar(stamp, o, h, l, c, v):
    if not all(map(market.valid, (o,h,l,c))) or not l <= min(o,c) <= max(o,c) <= h:
        return None
    if type(v) not in (int, float) or not math.isfinite(v) or v < 0:
        v = None
    return dict(time=stamp, open=o, high=h, low=l, close=c, volume=v)


def _rows(data):
    q = data['indicators']['quote'][0]
    for i, t in enumerate(data['timestamp']):
        if type(t) != int or t <= 0:
            continue
        values = []
        for k in ('open','high','low','close','volume'):
            col = q.get(k) or []
            values.append(col[i] if i < len(col) else None)
        yield t, _bar(t, *values)


def _daily(s, data, source, url):
    g = market.SYMS[s]
    zone = ZoneInfo(data['meta']['exchangeTimezoneName'])
    now = int(time.time())
    due = market.due(g, now)
    if g == 'Crypto':
        at = data['meta']['regularMarketTime']
        if not 0 < at <= now+15 or market.local(g, at).date().isoformat() <= due:
            raise ValueError('cached forming daily candle')
    bars = {}
    for t, bar in _rows(data):
        if not bar or t > now:
            continue
        date = dt.datetime.fromtimestamp(t, zone).date()
        day = date.isoformat()
        if day <= due and (g == 'Crypto' or date.weekday() < 5):
            bars[day] = dict(bar, time=day)
    if len(bars) < 2 or max(bars) != due:
        raise ValueError('missing completed daily history')
    return dict(bars=[bars[d] for d in sorted(bars)[-64:]], historyChecked=now,
                dailySource=source, dailyUrl=url)


def _nasdaq(s):
    kind = {'GLD':'etf', 'AAPL':'stocks', 'NVDA':'stocks', 'MSFT':'stocks'}[s]
    data = _get(f'https://api.nasdaq.com/api/quote/{s}/info?assetclass={kind}')['data']
    if data['symbol'] != s or data['assetClass'].lower() != kind:
        raise ValueError('unexpected Nasdaq asset')
    row = data['primaryData']
    raw = row['lastTradeTimestamp']
    if data['marketStatus'] == 'Closed':
        # Date-only official close: use session as-of, not retrieval time.
        stamp = dt.datetime.strptime(raw, '%b %d, %Y').replace(hour=16)
        source = 'Nasdaq · close (session date)'
    elif data['marketStatus'] == 'Open' and raw.endswith(' ET'):
        stamp = dt.datetime.strptime(raw[:-3], '%b %d, %Y %I:%M %p')
        source = 'Nasdaq · delay varies'
    else:
        raise ValueError('no regular session stamp')
    at = int(stamp.replace(tzinfo=ZoneInfo('America/New_York')).timestamp())
    price = float(row['lastSalePrice'].removeprefix('$').replace(',', ''))
    return _quote(s, price, at, source, f'https://www.nasdaq.com/market-activity/{kind}/{s.lower()}')


def yahoo(s):
    g = market.SYMS[s]
    url = 'https://finance.yahoo.com/quote/'+quote(s)+'/history/'
    history = live = None
    for host in ('query1', 'query2'):
        source = f'Yahoo Finance · {host}'
        try:
            data = _chart(s, '1d', host)
        except _ERRORS:
            continue
        if not history:
            try:
                history = _daily(s, data, source, url)
            except _ERRORS:
                pass
        if not live and g != 'Crypto':
            try:
                m = data['meta']
                live = _quote(s, m['regularMarketPrice'], m['regularMarketTime'], source, url)
            except _ERRORS:
                pass
        if history and (live or g == 'Crypto'):
            return dict(history, **(live or {}))
    if history and s in ('AAPL', 'MSFT', 'NVDA', 'GLD'):
        return dict(history, **_nasdaq(s))
    raise ValueError('no usable daily feed: '+s)


def _sessions(g, now, step, regular):
    # Expected regular buckets, including the short last hour. Jakarta's
    # Yahoo hourly grid remains anchored to the hour after lunch.
    today = market.local(g, now).replace(hour=0, minute=0, second=0, microsecond=0)
    slots = {}
    for ago in range(40 if step == 3600 else 10, -1, -1):
        day = today - dt.timedelta(days=ago)
        w = day.weekday()
        if g == 'FX':
            periods = [(1320 if w == 6 else 0, 1320 if w == 4 else 1440)] if w != 5 else []
        elif w > 4:
            continue
        elif g == 'IDX':
            periods = [(540,690), (840,975)] if w == 4 else [(540,720), (810,975)]
        else:
            periods = [(570,960)]
        midnight = int(day.timestamp())
        for start, stop in periods:
            a, b = midnight+60*start, midnight+60*stop
            if g in ('US','Gold') and regular.get('start') == a:
                b = min(b, regular['end'])
            if g == 'IDX' and step == 3600:
                a -= a % step
            for t in range(a, b, step):
                end = min(t+step, b)
                if end <= now:
                    slots[t] = end
    return slots


def _crypto_rows(s, step, backup):
    # Exchange candles have traded base volume, unlike Yahoo's rolling
    # crypto volume. Never splice venues in one window.
    if not backup:
        rows = _get(_CB+s+'/candles?granularity='+str(step))
        return 'Coinbase', [(t, _bar(t,o,h,l,c,v)) for t,l,h,o,c,v in rows]
    pair, key, _ = _PAIRS[s]
    data = _get(f'{_KR}OHLC?pair={pair}&interval={step//60}')
    if data['error']:
        raise ValueError('Kraken OHLC unavailable')
    return 'Kraken', [(t, _bar(t,float(o),float(h),float(l),float(c),float(v)))
                      for t,o,h,l,c,_,v,_ in data['result'][key]]


def _window(s, tf, step, backup):
    g = market.SYMS[s]
    crypto = g == 'Crypto'
    if crypto:
        source, rows = _crypto_rows(s, step, backup)
        now = int(time.time())
        expected = now//step*step-step
        # Even a cached response can contain an unfinished last candle.
        horizon = max((t for t,b in rows if b and type(t) == int and t <= now and not t%step), default=0)
        slots = {t:t+step for t,b in rows if type(t) == int and 0<t<=expected and not t%step}
    else:
        host = 'query2' if backup else 'query1'
        source = 'Yahoo Finance · '+host
        data = _chart(s, tf, host)
        m = data['meta']
        now = int(time.time())
        horizon = m['regularMarketTime']
        if type(horizon) != int or not 0 < horizon <= now+15:
            raise ValueError('invalid market timestamp')
        rows = list(_rows(data))
        regular = m.get('currentTradingPeriod', {}).get('regular', {})
        slots = _sessions(g, now, step, regular)
        expected = max(slots)
    bars = {}
    invalid = set()
    for t, bar in rows:
        if t not in slots:
            continue
        end = slots[t]
        # Allow the final print just before a session boundary only after
        # settlement time, never for an ordinary delayed intraday bar.
        final = not crypto and not market.active(g, end)
        if end > horizon and not (final and now >= end+1200 and horizon >= end-60):
            continue
        if bar:
            bars[t] = bar
        else:
            invalid.add(t)
    ordered = [bars[t] for t in sorted(bars)[-180:]]
    status = 'Missing'
    if ordered:
        last = ordered[-1]['time']
        lag = slots.get(expected, expected+step)-slots[last]
        active = market.active(g, now)
        volume = ordered[-1]['volume']
        if lag > (0 if crypto or not active else 2700) or (active and not crypto and now-horizon > 2700):
            status = 'Stale'
        elif (any(t > last for t in invalid) or
              (not s.startswith('^') and g != 'FX' and not volume)):
            status = 'Incomplete'
        elif not active:
            status = 'Closed'
        else:
            status = 'Recent' if crypto else 'Delayed'
    return dict(bars=ordered, checked=now, source=source, status=status)


def intraday(s, tf):
    if tf not in ('5m', '1h'):
        raise ValueError('unsupported interval')
    step = 300 if tf == '5m' else 3600
    candidates = []
    for backup in (False, True):
        try:
            result = _window(s, tf, step, backup)
        except _ERRORS:
            continue
        if result['status'] in ('Delayed', 'Recent', 'Closed'):
            return result
        candidates.append(result)
    if not candidates:
        raise ValueError('no usable intraday feed: '+s)
    return max(candidates, key=lambda x: x['bars'][-1]['time'] if x['bars'] else 0)
