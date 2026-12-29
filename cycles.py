"""Build disjoint metering periods within each reported limit length."""
from collections import Counter,defaultdict
from contextlib import closing
import json
import time
import meter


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
            samples[m].append((r,current,u,current,u,True))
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
            start=min(reset-m*60, first[1]//60*60)
            series.append(dict(minutes=m,reset=reset,start=start,end=reset,
                first=first[1],initial=first[2],last=last[3],used=last[4],active=bool(live)))
        for prev,nxt in zip(series,series[1:]):
            if prev['end']>nxt['start']:
                prev['end']=nxt['start']
                prev['active']=False
        result.extend(s for s in series if s['start']<=now and s['start']<s['end'])
    return sorted(result,key=lambda p:(p['active'],p['start'],p['minutes']),reverse=True)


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
