"""Daily multi-market snapshot, Python 3.9+. Call sync(path) periodically;
rows(path) is local only. One successful refresh per UTC date. On fetch or
validation failure sync raises and leaves the last good snapshot readable.

Source: TradingView public scanner (unofficial, potentially delayed). source
includes venue:symbol; asof is scanner update_time (UTC), not download time
or the fundamentals report date. Yahoo-style identifiers are translations,
not a guarantee of availability or identical pricing at Yahoo. Crypto uses
one USD spot venue per symbol, not aggregated volume. Futures are continuous
front contracts; rolls may differ. Index prices are points, FX quote currency
per base, USX means US cents, other prices in the indicated quote currency.

Daily screening fields: turnover = close x volume (approximate quote value,
not actual traded proceeds); pe = trailing P/E multiple; growth = YoY change
in trailing twelve-month revenue in percent; rsi = daily RSI(14), 0–100;
sector = provider classification. Missing/inapplicable values are None.
"""
import json
import math
import os
import re
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen


_COLUMNS = ('name description type typespecs currency sector close volume '
            'price_earnings_ttm total_revenue_yoy_growth_ttm RSI update_time').split()
# Provider symbol translations only; all names and values come from the scan.
_INDICES = {
    'SP:SPX': '^GSPC', 'DJ:DJI': '^DJI', 'NASDAQ:IXIC': '^IXIC',
    'NASDAQ:NDX': '^NDX', 'CBOE:VIX': '^VIX', 'IDX:COMPOSITE': '^JKSE',
    'IDX:LQ45': '^JKLQ45', 'SSE:000001': '000001.SS', 'NSE:NIFTY': '^NSEI',
    'BSE:SENSEX': '^BSESN', 'XETR:DAX': '^GDAXI', 'EURONEXT:PX1': '^FCHI',
    'FTSE:UKX': '^FTSE', 'TSX:TSX': '^GSPTSE', 'BMFBOVESPA:IBOV': '^BVSP',
    'KRX:KOSPI': '^KS11', 'SET:SET': '^SET.BK',
}
_FUTURES = {venue + ':' + root + '1!': root + '=F'
            for venue, roots in [('COMEX', 'GC SI HG'), ('NYMEX', 'CL NG PL PA HO RB'),
                                 ('CBOT', 'ZC ZW ZS ZM ZL'), ('ICEUS', 'KC CC CT SB OJ'),
                                 ('CME', 'LE HE GF')] for root in roots.split()}
_FUTURES['ICEEUR:BRN1!'] = 'BZ=F'
_CURRENCIES = set(('USD EUR JPY GBP CHF CAD AUD NZD IDR CNY CNH SGD THB MYR PHP '
                   'INR KRW HKD TWD VND SEK NOK DKK PLN HUF CZK MXN BRL TRY ZAR '
                   'AED SAR ILS PKR CLP COP PEN EGP').split())


def _number(x):
    return x if type(x) in (float, int) and math.isfinite(x) else None


def _convert(item):
    key = item['s']
    venue, symbol = key.split(':', 1)
    (s, name, kind, specs, unit, sector, price, volume, pe, growth,
     rsi, stamp) = item['d']
    if not name or not name.strip() or s != symbol:
        return None
    if key in _INDICES:
        group, s, unit = 'Index', _INDICES[key], 'points'
    elif key in _FUTURES:
        group, s = 'Commodity', _FUTURES[key]
    elif kind == 'forex' and s[:3] in _CURRENCIES and s[3:] in _CURRENCIES:
        group, unit, s = 'FX', s[3:], s + '=X'
    elif kind == 'spot' and unit == 'USD' and re.fullmatch('[A-Z0-9]+USD', s):
        group, s = 'Crypto', s[:-3] + '-USD'
    elif venue == 'IDX' and kind == 'stock' and re.fullmatch('[A-Z]{4}', s):
        group, s = 'IDX', s + '.JK'
    elif unit == 'USD' and re.fullmatch(r'[A-Z]+(?:[.][A-Z])?', s):
        if kind == 'fund' and 'etf' in specs:
            group = 'ETF'
        elif kind == 'dr' or (kind == 'stock' and 'common' in specs):
            group = 'US'
        else:
            return None
        s = s.replace('.', '-')
    else:
        return None
    if not unit:
        return None
    price, volume, rsi, stamp = map(_number, (price, volume, rsi, stamp))
    turnover = None
    if (group in ('IDX', 'US', 'ETF', 'Crypto') and price is not None
            and volume is not None and volume >= 0):
        turnover = _number(price * volume)
    if group not in ('US', 'IDX'):
        pe = growth = None
    asof = (datetime.fromtimestamp(stamp, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            if stamp and stamp > 0 else None)
    return dict(s=s, name=name.strip(), group=group, unit=unit, sector=sector or None,
                price=price, turnover=turnover, pe=_number(pe), growth=_number(growth),
                rsi=rsi if rsi is not None and 0 <= rsi <= 100 else None,
                asof=asof, source='TradingView ' + key)


_MARKETS = [('indonesia', 'IDX', 'stock'),
            ('america', 'NASDAQ NYSE AMEX CBOE ARCA', 'stock fund dr'),
            ('crypto', 'COINBASE KRAKEN', 'spot'), ('forex', 'FX_IDC', 'forex')]
_MIN = dict(IDX=500, US=2500, ETF=1000, Crypto=200, FX=50, Index=10, Commodity=15)


def _post(market, body):
    request = Request('https://scanner.tradingview.com/' + market + '/scan',
                      json.dumps(dict(body, columns=_COLUMNS)).encode(),
                      {'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'})
    with urlopen(request, timeout=25) as response:
        return json.load(response)


def _batch(market, body):
    offset = 0
    while True:
        reply = _post(market, dict(body, range=[offset, offset + 15000]))
        data, total = reply['data'], reply['totalCount']
        if not total or len(data) != min(15000, total - offset):
            raise ValueError('Incomplete scan: ' + market)
        yield from data
        offset += len(data)
        if offset == total:
            return


def _fetch():
    queries = [(market, {'filter': [dict(left=field, operation='in_range', right=values.split())
                                    for field, values in [('exchange', venues), ('type', kinds)]],
                         'sort': dict(sortBy='name', sortOrder='asc')})
               for market, venues, kinds in _MARKETS]
    queries.append(('global', {'symbols': {'tickers': list(_INDICES) + list(_FUTURES)}}))
    result = {}
    for market, body in queries:
        for item in _batch(market, body):
            row = _convert(item)
            if not row:
                continue
            old = result.get(row['s'])
            if not old or (row['turnover'] or 0) > (old['turnover'] or 0):
                result[row['s']] = row
    return sorted(result.values(), key=lambda r: (r['group'], r['s']))


def _validate(data, previous):
    def counts(items):
        return Counter((r['group'], field) for r in items
                       for field in ('s', 'price', 'sector', 'pe', 'growth', 'turnover', 'rsi')
                       if r[field] is not None)
    current = counts(data)
    for group, minimum in _MIN.items():
        if current[group, 's'] < minimum or current[group, 'price'] < minimum * 0.8:
            raise ValueError('Insufficient coverage: ' + group)
        if group in ('IDX', 'US'):
            for field in ('sector', 'pe', 'growth', 'turnover', 'rsi'):
                if not current[group, field]:
                    raise ValueError('Missing column: ' + field)
    for key, n in counts(previous).items():
        if n >= 10 and current[key] < n * 0.85:
            raise ValueError('Coverage dropped: ' + str(key))


def _read(path):
    try:
        with Path(path).open(encoding='utf-8') as stream:
            return json.load(stream)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def rows(path) -> list[dict]:
    """Read the last local snapshot even when stale; [] if not yet synced."""
    return _read(path).get('rows', [])


def _today():
    return datetime.now(timezone.utc).date().isoformat()


def sync(path):
    """Refresh if due. Return row count; retry on next call after any failure."""
    path = Path(path)
    previous, today = _read(path), _today()
    if previous.get('date') == today and previous.get('rows'):
        return len(previous['rows'])
    data = _fetch()
    _validate(data, previous.get('rows', []))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile('w', dir=path.parent, encoding='utf-8', delete=False)
    try:
        with tmp:
            json.dump(dict(date=today, rows=data), tmp, allow_nan=False,
                      ensure_ascii=False, separators=(',', ':'))
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return len(data)
