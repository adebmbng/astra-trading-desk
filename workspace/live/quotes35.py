"""Yahoo Finance charts for vetted directory rows. Python 3.9+, stdlib.
UTC seconds except daily exchange dates. Intraday candles can be forming.
Directory prices and source URLs are never used. No trade recommendations.
"""
import datetime as dt
import http.client
import json
import re
import time
from collections import OrderedDict
from threading import Lock
from urllib.parse import quote as escape
from zoneinfo import ZoneInfo

_SPAN = {'1d': '1y', '5m': '5d', '1h': '1mo'}
_STEP = {'5m': 300, '1h': 3600}
_SOURCE = 'Yahoo Finance · delay varies'
_GROUPS = ('IDX', 'US', 'ETF', 'Crypto', 'FX', 'Index', 'Commodity')


def _identity(row):
    s, g, u = row.get('s'), row.get('group'), row.get('unit')
    if not (isinstance(s, str) and len(s) <= 32 and
            re.fullmatch(r'\^?[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*(?:=[XF])?', s)
            and g in _GROUPS and isinstance(u, str)
            and re.fullmatch('[A-Za-z]{3}|points', u)):
        raise ValueError('invalid directory row')
    return s, g, u


def _fetch(host, s, tf):
    conn = http.client.HTTPSConnection(host, timeout=6)
    try:
        path = '/v8/finance/chart/' + escape(s, safe='')
        conn.request('GET', path + '?interval=' + tf + '&range=' + _SPAN[tf],
                     headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
        with conn.getresponse() as response:
            if response.status != 200:  # no redirects
                raise ValueError('chart unavailable')
            raw = response.read(1000001)
            if len(raw) > 1000000:
                raise ValueError('oversized chart')
            return json.loads(raw)['chart']['result'][0]
    finally:
        conn.close()


def _price(v):
    return type(v) in (int, float) and 1e-15 <= v < 1e12


def _previous(day, group):
    day -= dt.timedelta(days=1)
    while group != 'Crypto' and day.weekday() >= 5:
        day -= dt.timedelta(days=1)
    return day


def _parse(data, key, tf, now):
    s, g, unit = key
    m = data['meta']
    points = unit == 'points' and (s.startswith('^') or g == 'Index')
    if (m['symbol'] != s or m['dataGranularity'] != tf or
            (not points and m['currency'] != unit)):
        raise ValueError('chart mismatch')
    at, price = m['regularMarketTime'], m['regularMarketPrice']
    if type(at) != int or not 0 < at <= now + 15 or not _price(price):
        raise ValueError('invalid print')
    zone = ZoneInfo(m['exchangeTimezoneName'])
    end = m.get('currentTradingPeriod', {}).get('regular', {}).get('end')
    if type(end) != int or not 0 < end <= now + 7*86400:
        end = None
    event = dt.datetime.fromtimestamp(at, zone)
    settled = (g not in ('Crypto', 'FX', 'Commodity') and end is not None
               and now >= end + 1200 and end - 60 <= at <= end + 900)
    # When Yahoo has rolled to the next session require a closing print.
    if not settled and g in ('US','IDX','ETF','Index'):
        settled = (event.date() < dt.datetime.fromtimestamp(now, zone).date()
                   and event.hour >= 16 and zone.key in ('America/New_York','Asia/Jakarta'))
    due = event.date() if settled else _previous(event.date(), g)
    cols = data['indicators']['quote'][0]
    volumes = cols.get('volume') or []
    found = {}
    for i, t in enumerate(data['timestamp']):
        if type(t) != int or not 0 < t <= min(now, at):
            continue
        stamp = t
        if tf == '1d':
            day = dt.datetime.fromtimestamp(t, zone).date()
            if (g != 'Crypto' and day.weekday() >= 5 or
                    day == event.date() and not settled):
                continue
            stamp = day.isoformat()
        elif t % 60 or t == end:  # ignore quote ticks, including the closing print
            continue
        values = [cols[k][i] if i < len(cols[k]) else None
                  for k in ('open','high','low','close')]
        o, h, l, c = values
        if not all(map(_price, values)) or not l <= min(o,c) <= max(o,c) <= h:
            continue
        v = volumes[i] if i < len(volumes) else None
        if type(v) not in (int, float) or not 0 <= v < 1e20 or (not v and g in ('FX','Index')):
            v = None
        found[stamp] = dict(time=stamp, open=o, high=h, low=l, close=c, volume=v)
    if not found:
        raise ValueError('no valid candles')
    return dict(at=at, price=price, checked=now, end=end, event=event, due=due,
                bars=[found[k] for k in sorted(found)[-365:]])


def _load(key, tf):
    for host in ('query1.finance.yahoo.com', 'query2.finance.yahoo.com'):
        try:
            return _parse(_fetch(host, key[0], tf), key, tf, int(time.time()))
        except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError,
                TypeError, AttributeError, OverflowError, RecursionError):
            continue
    return None


def _status(g, x, now):
    if not x:
        return 'Missing'
    age = now - x['at']
    if age < -15 or now - x['checked'] > (35 if g == 'Crypto' else 420):
        return 'Stale'
    if g == 'Crypto':
        return 'Recent' if age < 60 else 'Delayed' if age <= 900 else 'Stale'
    end = x['end']
    if end and end <= now and end - 300 <= x['at'] <= end + 900 and age < 86400:
        return 'Closed'
    if age <= 2700:
        return 'Delayed'
    event = x['event']
    local = dt.datetime.fromtimestamp(now, event.tzinfo)
    if (g in ('US', 'IDX', 'ETF', 'Index') and local.weekday() >= 5
            and event.weekday() == 4 and event.hour >= 16 and age < 60*3600):
        return 'Closed'
    return 'Stale'


_tiers = (OrderedDict(), OrderedDict())  # demand, watchlist
_limits = (128, 64)
_guard = Lock()
_requests = [Lock() for _ in range(32)]


def _read(key, tf, hot=False):
    # Serialize matching requests without holding the LRU lock across I/O.
    k = key, tf
    with _requests[hash(k) % len(_requests)]:
        with _guard:
            tier = int(bool(hot) or k in _tiers[1])
            entry = _tiers[1].pop(k, None) or _tiers[0].pop(k, None)
        x, attempted, failed = entry or (None, 0, False)
        ttl = (30, 10)[tier] if key[1] == 'Crypto' else (300, 180)[tier]
        if tf != '1d':
            ttl = min(ttl, 60 if tf == '5m' else 180)
        if failed:
            ttl = 20
        if not entry or not 0 <= time.time() - attempted < ttl:
            new = _load(key, tf)
            attempted = time.time()
            failed = new is None
            x = new or x
        now = int(time.time())
        if x and not 0 <= now - x['checked'] < 86400:
            x = None
        with _guard:
            cache = _tiers[tier]
            cache[k] = x, attempted, failed
            if len(cache) > _limits[tier]:
                cache.popitem(last=False)
        status = 'Stale' if failed and x else _status(key[1], x, now)
        if x:
            x = dict(x, bars=[b.copy() for b in x['bars']])
        return x, status


def quote(row, hot=False):
    """Return a Quote; malformed directory rows raise ValueError."""
    key = s, g, unit = _identity(row)
    x, status = _read(key, '1d', hot)
    x = x or {}
    hist = x.get('bars', [])
    local = None
    if (status not in ('Missing', 'Stale') and len(hist) >= 2
            and hist[-1]['time'] == x['due'].isoformat()
            and hist[-2]['time'] == _previous(x['due'], g).isoformat()):
        local = 100 * (hist[-1]['close'] / hist[-2]['close'] - 1)
    return dict(s=s, name=row.get('name') or s, group=g, unit=unit,
                price=x.get('price'), at=x.get('at'), checked=x.get('checked'),
                status=status, source=_SOURCE,
                url='https://finance.yahoo.com/quote/' + escape(s, safe='') + '/history/',
                local=local, idr=local if unit == 'IDR' and g != 'Index' else None,
                day=hist[-1]['time'] if hist else None, bars=hist,
                signal='Withheld' if local is None else 'Context',
                trigger=None, invalid=None, reason='Reference only; no trading setup.')


def bars(row, tf):
    """Return an intraday Slice, timestamps in UTC seconds."""
    if tf not in _STEP:
        raise ValueError('unsupported interval')
    key = _identity(row)
    x, status = _read(key, tf)
    hist = x['bars'] if x else []
    if hist and status != 'Stale':
        if x['at'] - hist[-1]['time'] > _STEP[tf] + 60:
            status = 'Stale'
        elif not hist[-1]['volume'] and key[1] not in ('FX', 'Index'):
            status = 'Incomplete'
    source = _SOURCE + (' · provider rolling volume' if key[1] == 'Crypto' else '')
    return dict(bars=hist, status=status, source=source, checked=x and x['checked'])
