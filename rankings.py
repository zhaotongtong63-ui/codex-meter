"""Read-only public leaderboards. Never send a user's local measurements to a source."""
import concurrent.futures
import contextlib
from datetime import datetime, timedelta, timezone
import json
import os
import threading
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode
import meter

TTL=600
BOARDS=('people','models','apps','agents')
CLIENTS=('any','claude','codex','cursor','opencode','gemini','openclaw','hermes',
         'copilot','antigravity','grok','kimi','qwen','amp','qoder','workbuddy','kilo','droid')
SPANS=('day','week','month')
CACHE=meter.CACHE/'public-boards-v1'
_guard=threading.RLock()
_cached={}
_busy=set()
_attempt={}
_problem={}
_progress={}


class _FixedOrigin(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):
        raise ValueError('unexpected redirect')


def get(url):
    r=Request(url,headers={'Accept':'application/json,text/html',
                           'User-Agent':'CodexMeter/1.1 (local leaderboard reader)'})
    with build_opener(_FixedOrigin).open(r,timeout=9) as f:
        data=f.read(4500001)
        if len(data)>4500000 or f.status!=200:
            raise ValueError('unexpected response')
        return data


def span_bounds(span,today):
    if span=='day':return today,today
    if span=='week':return today-timedelta(days=6),today
    if span=='month':return today.replace(day=1),today
    if span=='all':return None,today
    raise ValueError('span')


def account_page(span,today,page,client):
    query={'period':span,'sortBy':'tokens','limit':100,'page':page}
    if client!='any':query['search']='client:'+client
    if span=='day':
        query.update({'period':'custom','from':today.isoformat(),'to':today.isoformat()})
    data=json.loads(get('https://tokscale.ai/api/leaderboard?'+urlencode(query)))
    pg=data['pagination']
    if (data['period']!=query['period'] or data['sortBy']!='tokens' or pg['page']!=page
        or pg['limit']!=100 or not 0<=pg['totalUsers']<=1_000_000):
        raise ValueError('metadata')
    total=pg['totalUsers']
    rows=[]
    for i,user in enumerate(data['users']):
        tokens=user['totalTokens']
        handle=user['username']
        if (type(tokens)!=int or not 0<=tokens<=9007199254740991 or not isinstance(handle,str)
            or not 1<=len(handle)<=100 or user['rank']!=(page-1)*100+i+1):
            raise ValueError('bad row')
        rows.append({'rank':user['rank'],'name':handle,'tokens':tokens})
    if len(rows)!=max(0,min(100,total-(page-1)*100)):
        raise ValueError('incomplete')
    return rows,total


def people(span,today,progress,client):
    a,b=span_bounds(span,today)
    rows,total=account_page(span,today,1,client)
    count=max(1,(total+99)//100)
    def snapshot():
        return dict(rows=list(rows),count=total,complete=len(rows)==total,
                    start=a.isoformat() if a else None,end=b.isoformat())
    # Keep a bounded number of public pages. If coverage ever becomes partial, do
    # not extrapolate a position below the last public profile actually received.
    def page(n):
        values,nusers=account_page(span,today,n,client)
        if nusers!=total:raise ValueError('source changed mid-read')
        return values
    def ordered(group):
        return (len({r['name'].casefold() for r in group})==len(group) and
                all(a['tokens']>=b['tokens'] for a,b in zip(group,group[1:])))
    if not ordered(rows):raise ValueError('ranking order')
    progress(1,min(count,30),snapshot())
    if count>1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for start in range(2,min(count,30)+1,2):
                for i,future in [(i,pool.submit(page,i)) for i in range(start,min(start+2,count+1,31))]:
                    try:chunk=future.result()
                    except (OSError,ValueError,TypeError,KeyError):return snapshot()
                    if not ordered(rows+chunk):return snapshot()
                    rows.extend(chunk)
                    progress(i,min(count,30),snapshot())
    return snapshot()


def wall_day():
    return datetime.now(timezone.utc).date()


def fetch(kind,span,tag,client):
    def progress(done,total,snapshot):
        with _guard:
            _progress[tag]=[done,total]
            if not _cached.get(tag) or _cached[tag].get('partial'):
                _cached[tag]={'boards':{span:snapshot},'fetched':int(time.time()),'partial':True}
    if kind=='people':
        today=wall_day()
        obj=people(span,today,progress,client)
        if span!='all' and today!=wall_day():raise ValueError('date changed')
        return {span:obj}
    if kind=='agents':
        import agent_boards
        return {span:agent_boards.get_board(span,get)}
    import router_boards
    if kind=='models':
        data=router_boards.parse_models(get('https://openrouter.ai/rankings'))
    elif kind=='apps':
        data=router_boards.parse_apps(get('https://openrouter.ai/apps'))
    else:raise ValueError('unknown board')
    for k in SPANS:
        rows=data[k]['rows']
        if not rows or len(rows)>1000:raise ValueError('empty')
        data[k].update(count=len(rows),complete=True)
    return data


def _refresh(kind,span,tag,client):
    try:
        snap={'boards':fetch(kind,span,tag,client)}
        snap['fetched']=int(time.time())
        with _guard:
            old=_cached.get(tag,{}).get('boards',{}).get(span)
            new=snap['boards'][span]
            if old and old.get('complete') and not new['complete'] and new.get('end')==old.get('end'):
                _problem[tag]='公开名单在翻页期间有变化，暂时保留上次完整榜单。'
                return
            _cached[tag]=snap
            _problem.pop(tag,None)
        # Cache public data only, never the local comparison or conversation names.
        with contextlib.suppress(OSError):
            CACHE.mkdir(parents=True,exist_ok=True)
            tmp=CACHE/(tag+'.'+str(os.getpid())+'.tmp')
            tmp.write_text(json.dumps(snap,ensure_ascii=False),encoding='utf-8')
            tmp.replace(CACHE/(tag+'.json'))
    except Exception as exc:
        with _guard:
            _problem[tag]='公开榜单数据发生变化，请稍后重试。' if isinstance(exc,(ValueError,KeyError,TypeError)) else '暂时无法连接榜单来源，请检查网络后重试。'
    finally:
        with _guard:
            _busy.discard(tag)
            _progress.pop(tag,None)


def local_total(start,end):
    def midnight(d):return int(datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp()*1000)
    a=midnight(start) if start else 0
    b=midnight(end)+86400000
    with contextlib.closing(meter.connect()) as conn:
        return conn.execute('SELECT coalesce(sum(total),0) FROM events WHERE ts>=? AND ts<?',(a,b)).fetchone()[0]


def read(params):
    kind=params.get('view',['people'])[0]
    span=params.get('span',['week'])[0]
    client=params.get('client',['any'])[0]
    force=params.get('force',['0'])==['1']
    if kind not in BOARDS or client not in CLIENTS or not (span in SPANS or kind in ('people','agents') and span=='all'):
        raise ValueError('board or period')
    tag=kind+('-'+span if kind in ('people','agents') else '')
    if kind=='people' and client!='codex':tag+='-'+client
    now=int(time.time())
    with _guard:
        if tag not in _cached:
            _cached[tag]={}
            with contextlib.suppress(OSError,ValueError,TypeError,AttributeError,KeyError):
                obj=json.loads((CACHE/(tag+'.json')).read_text(encoding='utf8'))
                if type(obj['fetched'])==int and 0<obj['fetched']<=now and isinstance(obj['boards'][span]['rows'],list):
                    _cached[tag]=obj
        snapshot=_cached[tag]
        board=snapshot.get('boards',{}).get(span)
        fetched=snapshot.get('fetched',0)
        needs_date=bool(kind=='people' and board and board['end']!=wall_day().isoformat())
        due=force or not board or now-fetched>=TTL or needs_date
        if due and tag not in _busy and now-_attempt.get(tag,0)>=(20 if force else 90):
            _attempt[tag]=now
            _busy.add(tag)
            _problem.pop(tag,None)
            threading.Thread(target=_refresh,args=(kind,span,tag,client),daemon=True).start()
        out={'board':board,'loading':tag in _busy,'error':_problem.get(tag),
             'progress':_progress.get(tag),'fetched':fetched,'outdated':needs_date or now-fetched>=TTL}
    if board and kind=='people' and client in ('any','codex'):
        out['local']=local_total(board['start'],board['end'])
    return out
