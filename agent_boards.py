"""Parse Tokscale's published agent rankings, without loading remote scripts."""
from datetime import date
import json
import re


_PERIODS = {
    'week': '7d', '7d': '7d', '7': '7d',
    'month': '30d', '30d': '30d', '30': '30d', '': '30d',
    'all': 'all',
}


def board_url(span):
    """Agent windows are rolling UTC days, unlike the human calendar-month board."""
    period = _PERIODS.get(str(span if span is not None else ''))
    if not period:
        raise ValueError('Unsupported agent period')
    extra = '' if period == '30d' else '&period=' + period
    return 'https://tokscale.ai/leaderboard?view=agents' + extra + '&sort=tokens'


def _read_public_payload(html):
    # Read just the JSON strings carrying the public page's server-rendered
    # data. The visible HTML table presents rounded values (e.g. 9.3T).
    decoder = json.JSONDecoder()
    parts = []
    for token in re.finditer(r'self\.__next_f\.push\(\s*(?=\[1,)', html):
        try:
            chunk, _ = decoder.raw_decode(html, token.end())
        except json.JSONDecodeError:
            continue
        if isinstance(chunk, list) and len(chunk) == 2 and isinstance(chunk[1], str):
            parts.append(chunk[1])
    data = ''.join(parts)
    for found in re.finditer(r'\{\s*"kind"\s*:\s*"agents"\s*,', data):
        try:
            obj, _ = decoder.raw_decode(data, found.start())
        except json.JSONDecodeError:
            continue
        if obj.get('sort') == 'tokens' and isinstance(obj.get('rows'), list):
            return obj
    raise ValueError('No readable Tokscale agent ranking')


def get_board(span, get):
    url = board_url(span)
    period = _PERIODS[str(span if span is not None else '')]
    root = _read_public_payload(get(url).decode('utf-8'))
    coverage = root.get('coverage') or {}
    if root.get('period') != period or coverage.get('period') != period:
        raise ValueError('Unexpected agent period')
    start, end = coverage.get('start'), coverage.get('end')
    if period != 'all' or (start and end):
        n = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
        if n < 1 or (period != 'all' and n != int(period[:-1])):
            raise ValueError('Unexpected agent interval')

    rows = []
    seen = set()
    for item in root['rows']:
        key, name = item['key'], item['name']
        tokens, users = item['tokens'], item['activeUsers']
        if (not isinstance(key, str) or not re.fullmatch(r'[\w.\-/:]{1,100}', key)
                or key in seen or not isinstance(name, str) or not 0 < len(name) <= 160
                or type(tokens) is not int or not 0 <= tokens < 2**53
                or type(users) is not int or users < 0):
            raise ValueError('Invalid Tokscale agent row')
        seen.add(key)
        rows.append(dict(rank=0, name=name, author=key, tokens=tokens,
                         approx=False, users=users))
    if not rows:
        raise ValueError('Empty Tokscale agent ranking')
    rows.sort(key=lambda row: -row['tokens'])
    for i, row in enumerate(rows, 1):
        row['rank'] = i
    # Complete means every published row was parsed. Tokscale can itself cap
    # the list, so expose the original truncation flag separately.
    return dict(start=start, end=end, rows=rows, count=len(rows), complete=True,
                truncated=bool(root.get('truncated')), accounts=coverage.get('accounts'),
                lastDataAt=coverage.get('lastDataAt'), source=url)
