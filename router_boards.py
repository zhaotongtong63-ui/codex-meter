"""Read public OpenRouter rankings snapshots. No network or local state.

Source and attribution: https://openrouter.ai/rankings and https://openrouter.ai/apps
OpenRouter, CC BY 4.0. Parsed, normalized and sorted by token volume.
"""
from datetime import date
from decimal import Decimal
import html
import json
import re

_JSON = json.JSONDecoder()
_SCALE = {'': 1, 'K': 10**3, 'M': 10**6, 'B': 10**9, 'T': 10**12, 'Q': 10**15}
_CAPTIONS = {
    'Model rankings by tokens processed': 'week',
    'Models ranked by tokens processed on OpenRouter over the last 24 complete hours': 'day',
    'Models ranked by tokens processed on OpenRouter over the trailing thirty days': 'month',
}


def _document(raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 12 * 1024**2:
        raise ValueError('Unexpected public ranking payload')
    return raw.decode('utf-8')


def _stream(doc):
    """Decode JSON string chunks without executing page scripts."""
    pieces = []
    for found in re.finditer(r'self\.__next_f\.push\(\[1,\s*(?=")', doc):
        try:
            data, _ = _JSON.raw_decode(doc, found.end())
        except (ValueError, RecursionError):
            continue
        pieces.append(data)
    return ''.join(pieces)


def _name(text):
    if not isinstance(text, str):
        raise ValueError('Missing display label')
    label = ' '.join(text.split())
    if not label or len(label) > 180 or not label.isprintable():
        raise ValueError('Invalid display label')
    return label


def _integer(n):
    if isinstance(n, str) and re.fullmatch(r'[0-9]{1,18}', n):
        n = int(n)
    if type(n) is not int or not 0 <= n <= 2**53 - 1:
        raise ValueError('Invalid usage counter')
    return n


def _text(fragment):
    return ' '.join(html.unescape(re.sub('<[^>]*>', '', fragment)).split())


def _weekly_details(stream, asof):
    """Only supplement the public leaderboard with matching weekly rows."""
    key = '"modelLinks":'
    if key not in stream or not asof:
        return {}
    links, _ = _JSON.raw_decode(stream, stream.index(key)+len(key))
    for found in re.finditer(r'"data":(?=\[\{"date":)', stream):
        data, pos = _JSON.raw_decode(stream, found.end())
        if '"queryKey":["rankings","models",{"view":"week"}]' not in stream[pos:pos+420]:
            continue
        entries = {}
        for row in data:
            link = links.get(row['variant_permaslug'])
            if not link or row['date'][:10] != asof:
                continue
            pair = (link['shortName'], link['author'])
            count = _integer(row['total_prompt_tokens']) + _integer(row['total_completion_tokens'])
            entries[pair] = (_integer(count), _integer(row['count'])) if pair not in entries else None
        return entries
    return {}


def _tokens(display, exact):
    match = re.fullmatch(r'([0-9]{1,16}(?:\.[0-9]{1,6})?)\s*([KMBTQ]?)(?: tokens?)?', display.replace(',', ''))
    if not match:
        raise ValueError('Unknown abbreviated token count')
    number, unit = match.groups()
    value = Decimal(number) * _SCALE[unit]
    if value <= 0 or value != int(value):
        raise ValueError('Unexpected token count')
    rounded = _integer(int(value))
    # The visible table abbreviates values to three significant figures.
    if exact and abs(exact[0] - rounded) <= Decimal(10) ** (value.adjusted() - 2) / 2:
        return exact[0], False, exact[1]
    return rounded, bool(unit), None


def _model_table(body, details):
    rows = []
    for record in re.findall(r'<tr\b[^>]*>(.*?)</tr>', body, re.S):
        if '<td' not in record:
            continue
        cells = [_text(v) for v in re.findall(r'<t[dh]\b[^>]*>(.*?)</t[dh]>', record, re.S)]
        if len(cells) != 5 or _integer(cells[0]) != len(rows)+1:
            raise ValueError('Malformed model ranking')
        rank, name, author, display, change = cells
        exact = details.get((name.removesuffix('*').strip(), author))
        tokens, approx, requests = _tokens(display, exact)
        if change.lower() == 'new':
            change = '新上榜'
        elif not re.fullmatch(r'[+−-]?[0-9][0-9,.]*%', change):
            change = ''
        rows.append(dict(rank=int(rank), name=_name(name), author=_name(author),
                         tokens=tokens, approx=approx, requests=requests, change=change))
    if not rows:
        raise ValueError('Empty model ranking')
    return rows


def parse_models(raw: bytes) -> dict:
    """Day is the trailing 24 complete hours. Week and month use complete UTC days."""
    doc = _document(raw)
    match = re.search(r'Usage data through.{0,130}?datetime="(\d{4}-\d{2}-\d{2})', doc, re.I | re.S)
    asof = date.fromisoformat(match[1]).isoformat() if match else None
    try:
        details = _weekly_details(_stream(doc), asof)
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
        details = {}  # Public table remains usable without optional precision metadata.
    result = {}
    for body in re.findall(r'<table\b[^>]*>(.*?)</table>', doc, re.S):
        caption = re.search(r'<caption\b[^>]*>(.*?)</caption>', body, re.S)
        period = _CAPTIONS.get(_text(caption[1])) if caption else None
        if period:
            rows = _model_table(body, details if period == 'week' else {})
            result[period] = dict(asof=None if period == 'day' else asof, rows=rows)
    if set(result) != {'day', 'week', 'month'}:
        raise ValueError('Expected all three OpenRouter model leaderboards')
    return result


def parse_apps(raw: bytes) -> dict:
    """Use the app page's global list only, excluding promoted and category lists."""
    stream = _stream(_document(raw))
    field = '"globalRankingMap":'
    try:
        groups, _ = _JSON.raw_decode(stream, stream.index(field)+len(field))
        result = {}
        for period in ('day', 'week', 'month'):
            rows = []
            seen = set()
            for item in groups[period]:
                app_id = _integer(item['app_id'])
                if app_id in seen:
                    raise ValueError('Duplicate app in global ranking')
                seen.add(app_id)
                rows.append(dict(name=_name(item['app']['title']), author='',
                                 tokens=_integer(item['total_tokens']), approx=False,
                                 requests=_integer(item['total_requests']), change=''))
            if not rows:
                raise ValueError('Empty app ranking')
            rows.sort(key=lambda r: r['tokens'], reverse=True)
            for rank, row in enumerate(rows, 1):
                row['rank'] = rank
            result[period] = dict(asof=None, rows=rows)
        return result
    except (TypeError, KeyError, RecursionError, ValueError) as exc:
        raise ValueError('Invalid OpenRouter app leaderboard') from exc
