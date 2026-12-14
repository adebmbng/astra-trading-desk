"""Read the actual dated attachments. Never execute HTML or invoke a publisher."""
import datetime as dt
import hashlib
import html
import json
import os
import re
import stat
from contextlib import ExitStack
from urllib.parse import unquote, urlsplit

import market
import modules

LABELS = {'morning':'Morning', 'midday':'IDX Midday', 'close':'IDX Close', 'prep':'US Prep', 'sunday':'Weekly'}
NAMES = {market.view(s, {}, {}, 0)['name']: s for s in market.SYMS}
DATED = re.compile(r'(?:Desk-(morning|midday|close|prep|sunday)|Trading-Desk)-(\d{4}-\d\d-\d\d-\d{6})(?:-(\d{6}))?-WIB\.html')
MAX_BYTES = 2_000_000
YAHOO_HOSTS = {'query1.finance.yahoo.com', 'query2.finance.yahoo.com'}


def plain(value):
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', value)).split())


def source(block):
    found = re.search(r'href="([^"]+)"', block)
    return modules.link(html.unescape(found[1])) if found else ''


def price(value):
    m = re.match(r'([0-9,.]+)\s', value)
    if m:
        result = float(m[1].replace(',', ''))
        if market.valid(result):
            return result
    return None


def scanner_symbol(title, url):
    parts = title.split(' · ')
    if parts[0] in ('Confirmed close', 'Watch only', 'Historical only'):
        parts = parts[1:]
    ticker = parts[0] if parts else ''
    parsed = urlsplit(url)
    if parsed.scheme != 'https':
        return ''
    path = unquote(parsed.path)
    if parsed.hostname in YAHOO_HOSTS:
        match = re.fullmatch(r'/v8/finance/chart/([A-Z0-9.^=-]{1,30})', path)
        if match and ticker in (match[1], match[1].removesuffix('.JK')):
            return match[1]
    elif parsed.hostname == 'api.exchange.coinbase.com':
        match = re.fullmatch(r'/products/([A-Z0-9]{1,26})-USD/candles', path)
        if match and ticker in (match[1], match[1]+'-USD'):
            return match[1]+'-USD'
    return ''


def extract(page, slot):
    quotes, ideas, news, notes = [], [], [], []
    if not page.rstrip().endswith('</html>') or 'Generated ' not in page:
        raise ValueError('Incomplete report')
    if slot == 'morning':
        for box in re.findall(r'<div class=box>(.*?)</div>', page, re.S):
            notes.append(plain(box))
        for block in page.split('<details class=asset>')[1:]:
            block = block.split('</details>')[0]
            head, body = block.split('</summary>')
            name, value, local, idr = re.findall(r'<span[^>]*>(.*?)</span>', head)
            symbol = NAMES[plain(name).split(' ›')[0]]
            text = f'{plain(name)} · {plain(value)} · Local {plain(local)} · IDR {plain(idr)} · {plain(body)}'
            row = dict(s=symbol, price=price(plain(value)+' unit'), text=text, url=source(body))
            quotes.append(row)
            if 'class=level' in body:
                ideas.append(dict(row, title='Watch only · '+symbol))
        if len(quotes) != len(market.SYMS):
            raise ValueError('Incomplete morning')
    else:
        for block in re.findall(r'<article>(.*?)</article>', page, re.S):
            text = plain(block)
            name, rest = text.split(' · ', 1)
            quotes.append(dict(s=NAMES[name], price=price(rest), text=text, url=source(block)))
    for section in page.split('<h2>')[1:]:
        if not section.startswith(('Calendar & markets','Opportunity research')):
            continue
        section = section.split('<details><summary>Method and limits')[0].split('</section>')[0]
        notes.append(plain(section.split('<details')[0]))
        for block in re.findall(r'<details(?: open)?>(.*?)</details>',section,re.S):
            head, body = block.split('</summary>',1)
            title, text, url = plain(head), plain(body), source(body)
            row = dict(title=title,text=text,url=url)
            if section.startswith('Opportunity research'):
                ideas.append(dict(row,s=scanner_symbol(title,url),price=price(text)))
            else:
                news.append(row)
    if not quotes and not news and not ideas:
        raise ValueError('Empty report')
    return dict(quotes=quotes,ideas=ideas,news=news,notes=notes)


def read_regular(folder, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError('Invalid archive file')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_BYTES:
        raise ValueError('Archive file too large')
    return raw


def read_marker(folder, slot):
    try:
        marker = json.loads(read_regular(folder, 'last-'+slot+'.json').decode())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return marker if isinstance(marker, dict) else None


def read_folder(folder, standalone, key=None):
    candidates = []
    for name in os.listdir(folder):
        match = DATED.fullmatch(name)
        if match and (match[1] is None) == standalone:
            candidates.append((match[2], match[3] or '', name, match[1] or 'morning'))

    result = {}
    originals = {}
    markers = {}
    for stamp, _, name, slot in sorted(candidates):
        if slot not in markers:
            markers[slot] = read_marker(folder, slot)
        marker = markers[slot]
        if marker is None:
            continue
        try:
            t = dt.datetime.strptime(stamp,'%Y-%m-%d-%H%M%S').replace(tzinfo=modules.WIB)
            identity = (slot,t.date())
            day = str(t.date())
            raw = read_regular(folder, name)
            sha = hashlib.sha256(raw).hexdigest()
            if marker.get('file') == name and marker.get('sha256') != sha:
                continue
            # Keep the first publication of identical bytes even when a marker names a later copy.
            original = (identity,sha)
            if original not in originals:
                contents = extract(raw.decode(),slot)
                originals[original] = dict(key=slot+'-'+stamp+'-'+sha[:16], label=LABELS[slot],
                                           at=int(t.timestamp()), date=day,
                                           stamp=t.strftime('%Y-%m-%d %H:%M:%S WIB'),sha=sha,**contents)
            if marker.get('day') != day or marker.get('file') == name:
                report = originals[original]
                if key is None:
                    result[identity] = report
                elif report['key'] == key:
                    return report
        except (OSError,ValueError,KeyError,AttributeError,TypeError):
            continue
    return result if key is None else None


def load(root, key=None):
    result = {}
    for parts, standalone in [((root.name, 'reports'), False), (('desk', 'briefs'), True)]:
        try:
            with ExitStack() as stack:
                # Anchor traversal at the trusted workspace and open each child without following links.
                flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                fd = os.open(root.parent, flags)
                stack.callback(os.close, fd)
                for part in parts:
                    fd = os.open(part, flags, dir_fd=fd)
                    stack.callback(os.close, fd)
                reports = read_folder(fd, standalone, key)
        except OSError:
            continue
        if key is not None:
            if reports is not None:
                return reports
            continue
        for identity, report in reports.items():
            result.setdefault(identity, report)
    return sorted(result.values(),key=lambda r:r['at'],reverse=True) if key is None else None


def compare(at, base, group, bars, now):
    """First scheduled session strictly after publication; never skip a missing day."""
    missing = dict(status='Missing')
    if group not in market.ZONES or not market.valid(base):
        return missing
    start = market.local(group,at)
    day = start.date()
    if group not in ('Crypto','FX') and start.hour >= 16:
        day += dt.timedelta(days=1)
    while group != 'Crypto' and day.weekday() >= 5:
        day += dt.timedelta(days=1)
    target = day.isoformat()
    if target > market.due(group,now):
        return dict(status='Pending',day=target)
    candidates = [b.get('close') for b in bars if b.get('time') == target]
    if len(candidates) != 1 or not market.valid(candidates[0]):
        return dict(missing,day=target)
    close = candidates[0]
    return dict(status='Completed',day=target,close=close,change=round(100*(close/base-1),2))
