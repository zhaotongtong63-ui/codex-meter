"""Build disjoint metering periods within each reported limit length."""
from collections import Counter,defaultdict
from contextlib import closing
import json
import time
import meter


def current(official, logged, now):
    """Within a window use the freshest reading. Late events must not undo a reset."""
    direct = official.get('timestamp', 0)
    stamp = logged.get('timestamp', 0)
    if not direct or not official.get('windows'):
        return dict(logged, mode='log')
    if stamp <= direct or (official.get('plan') and logged.get('plan') and
                           official['plan'] != logged['plan']):
        return dict(official, mode='official')
    recent = {w['minutes']: w for w in logged.get('windows', [])}
    merged = []
    for old in official['windows']:
        m = old['minutes']
        row = recent.get(m)
        end = row and row.get('reset')
        # A fresh 0% period may be visible just before its theoretical start.
        if (end and now < end <= stamp + m*60 + 120 and
                end >= (old.get('reset') or 0) - 90):
            merged.append(dict(row, observed=stamp, source='log'))
        else:
            merged.append(dict(old, observed=direct, source='official'))
    return dict(official, windows=merged, timestamp=max(w['observed'] for w in merged),
                mode='log' if any(w['source']=='log' for w in merged) else 'official')


def periods(conn,quota,now):
    samples=defaultdict(list)
    for (raw,) in conn.execute("SELECT json_extract(meta,'$.periods') FROM files WHERE json_extract(meta,'$.periods') IS NOT NULL"):
        for key,(first,low,last,used) in json.loads(raw).items():
            minutes,reset=map(int,key.split('/'))
            samples[minutes].append((reset,first,low,last,used,False))
    current=quota.get('timestamp') or 0
    for w in quota.get('windows',[]):
        m,r,u=w['minutes'],w.get('reset'),w['used']
        if r and current and r>now:
            observed=w.get('observed') or current
            samples[m].append((r,observed,u,observed,u,True))
    result=[]
    for m,points in samples.items():
        groups=[]
        for p in sorted(points):
            if not groups or p[0]-groups[-1][0][0]>90:
                # Some older logs have a late, isolated reset timestamp several minutes
                # away from the continuously observed window, deep inside that window.
                if not (groups and m>=10080 and p[0]-groups[-1][0][0]<360 and
                        p[1] > p[0]-m*60+3600 and p[2]>5):
                    groups.append([])
            groups[-1].append(p)
        series=[]
        for cluster in groups:
            reset=Counter(p[0] for p in cluster).most_common(1)[0][0]
            last=max(cluster,key=lambda p:(p[3],p[5],p[4]))
            first=min(cluster,key=lambda p:(p[1],p[2]))
            live=next((p for p in cluster if p[5]),None)
            if live:reset=live[0]
            # At an early reset there may be many calls in the same minute.
            # The first new sample is a better boundary than rounding back to :00.
            start=min(reset-m*60,first[1])
            series.append(dict(minutes=m,reset=reset,start=start,end=reset,
                first=first[1],initial=first[2],last=last[3],used=last[4],active=bool(live)))
        # Logs from several open sessions can alternate between the previous
        # and new windows. Recover the newest observed window even on restart.
        # The old session may only appear *after* the new one. Compare the
        # windows, not the order of first writes, and keep limit lengths separate.
        if any(w['minutes']==m and w.get('reset') for w in quota.get('windows',[])):
            live_period=next((p for p in reversed(series)
                              if p['first']<=now<p['reset'] and p['start']<=now),None)
            for p in series:
                p['active']=p is live_period
        for prev,nxt in zip(series,series[1:]):
            if nxt['start']>now:continue
            early=prev['reset']>nxt['start']+90
            if early and nxt['initial']<=5 and prev['last']>=nxt['start']-120:
                # An older session still reported usage right up to the handover.
                nxt['start']=nxt['first']
            nxt['transition']=dict(at=nxt['first'],early=early,
                before=prev['used'],after=nxt['initial'],previousReset=prev['reset'])
            if prev['end']>nxt['start']:
                prev['end']=nxt['start']
                prev['active']=False
        result.extend(s for s in series if s['start']<=now and s['start']<s['end'])
    return sorted(result,key=lambda p:(p['active'],p['start'],p['minutes']),reverse=True)


def summary(conn,quota,now):
    """Compute the overview and drill-down from the same disjoint periods."""
    chosen={p['minutes']:p for p in periods(conn,quota,now) if p['active']} if conn else {}
    windows=[]
    for row in quota.get('windows',[]):
        m=row['minutes']
        r=row.get('reset')
        w=dict(row,start=r-m*60 if r else None,total=None)
        w.setdefault('observed',quota.get('timestamp'))
        w.setdefault('source',quota.get('mode','log'))
        p=chosen.get(m)
        if p and r:
            if p['reset']>r+90 or p['last']>(w['observed'] or 0):
                w['source']='log'
            w.update(start=p['start'],reset=p['reset'],used=p['used'],observed=p['last'],
                     transition=p.get('transition'))
            if p['start']<=now<p['end']:
                w['total']=conn.execute('SELECT coalesce(sum(total),0) FROM events WHERE ts>=? AND ts<?',
                                        (p['start']*1000,p['end']*1000)).fetchone()[0]
        windows.append(w)
    newest=max(windows,key=lambda w:w['observed'] or 0,default={})
    return dict(windows=windows,mode=newest.get('source',quota.get('mode')),
                plan=quota.get('plan'),timestamp=newest.get('observed',quota.get('timestamp')))


def read(params,quota,labels):
    now=int(time.time())
    requested=int(params.get('reset',[0])[0])
    minutes=int(params.get('minutes',[0])[0])
    with closing(meter.connect()) as conn:
        options=periods(conn,quota,now)
        if not options:return dict(options=[],selected=None,sessions=[])
        selected=next((p for p in options if p['minutes']==minutes and abs(p['reset']-requested)<=90),None)
        if selected is None:selected=next((p for p in options if p['minutes']==minutes),options[0])
        a,b=selected['start']*1000,selected['end']*1000
        sessions=conn.execute("""SELECT sid,sum(inp),sum(cached),sum(outp),sum(reason),sum(total),
                       count(*),max(ts),max(kind) FROM events WHERE ts>=? AND ts<? GROUP BY sid
                       ORDER BY sum(total) DESC""",(a,b)).fetchall()
        info=labels({s[0] for s in sessions},params.get('names')==['1'])
        data=[dict(id=sid,values=values,meta=info[sid]) for sid,*values in sessions]
        return dict(options=options,selected=selected,sessions=data)
