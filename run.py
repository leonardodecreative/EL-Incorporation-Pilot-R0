"""Offline bounded numerical pilot. No dependency on model or archived runtime."""
import argparse, copy, gzip, hashlib, json, math, pathlib, random

P = pathlib.Path(__file__).resolve().parent
ARMS = ('intact','shuffled','queue','blocked','donor')
def enc(x): return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def hashof(x): return hashlib.sha256(enc(x)).hexdigest()
def grid(r):
    levels=(-3,-1,1,3); rows=[[] for _ in range(4)]
    for _ in range(6):
        a,b,c=[r.sample(range(4),4) for _ in range(3)]
        for i in range(4): rows[i].extend(levels[c[(a[i]+b[j])%4]] for j in range(4))
    assert all(sorted(row)==[-3]*6+[-1]*6+[1]*6+[3]*6 for row in rows)
    for j in range(24): assert len({row[j] for row in rows})==4
    return rows

def fixture(seed):
    rng=random.Random(seed); cues=grid(rng); targets=grid(rng)
    mapping=rng.sample(range(4),4); shift=rng.randrange(1,4)
    trials=[(i,v) for i in range(4) for v in (.96,.98,1.02,1.04)]
    rng.shuffle(trials); test=[(i,v) for i in range(4) for v in (.97,1.03)]
    order=rng.sample(range(16),16)
    return dict(seed=seed,cues=cues,targets=targets,mapping=mapping,
                shift=shift,train=trials,test=test,shuffle=order)

def node():
    return dict(base=0.,Y=[],X=[],angle=45.,mode='empty',cargo=None,
                recovery=0.,U=1.,credit=0.,overflow=0.,spent=0.,seq=0,pending=None)
def debit(n,c):
    assert c>=0 and n['U']+1e-10>=c
    n['U']-=c; n['spent']+=c
def add_supply(n,v):
    actual=min(v,2-n['U']); n['U']+=actual; n['credit']+=actual; n['overflow']+=v-actual
def age(n,raw):
    for y in n['Y']:
        if (y['kind'],y['payload'])!=raw: y['quality']*=math.exp(-1/16)
    n['Y']=[y for y in n['Y'] if y['quality']>=.12]
def add(n,k,p,t,parents=()):
    n['seq']+=1
    y=dict(id=n['seq'],kind=k,payload=p,t=t,quality=1.,picked=False,parents=list(parents))
    n['Y'].append(y); n['Y']=n['Y'][-16:]
    return y
def forecast(n,q):
    ws=[math.exp(-sum((a-b)**2 for a,b in zip(q,x['payload'][0]))/2) for x in n['X']]
    total=math.fsum(ws)
    return [math.fsum(w*x['payload'][1] for w,x in zip(ws,n['X']))/(1+total) if total>=1 else None,total]
def accept(n,c):
    if any(x['id']==c['id'] for x in n['X']): return 'redundant'
    assert c['kind']=='pair' and len(c['payload'][0])==2 and all(math.isfinite(x) for x in (*c['payload'][0],c['payload'][1]))
    n['X'].append(copy.deepcopy(c)); n['X']=n['X'][-32:]
    return 'incorporated'
def process(n,t,within,raw,arm,episode):
    log=dict(t=t,opening=n['U'],mode=n['mode'],a=n['angle'])
    if within==1 and episode>0: add_supply(n,.9); log['supply']=.9
    # Frame input is a scalar only, with event timing supplied equally across arms.
    kind='cue' if within==1 else 'outcome' if within==2 else None
    age(n, (kind,raw) if kind else None)
    if kind and raw is not None and math.isfinite(raw):
        ref=n['base']; q=[raw,raw-ref]; n['base']+=q[1]/8
        trace=add(n,kind,raw,t)
        log['sample']=[trace['id'],raw,ref,q[1]]
        if kind=='cue':
            n['pending']=[trace['id'],q]
            log['forecast_before_outcome']=forecast(n,q)
        else:
            pending=n['pending']; n['pending']=None
            if pending and any(y['id']==pending[0] for y in n['Y']):
                pair=add(n,'pair',[pending[1],raw],t,[pending[0],trace['id']])
                log['pair']=pair['id']
    elif kind=='outcome': n['pending']=None; log['missing_outcome']=True
    eligible=[y for y in n['Y'] if y['kind']=='pair' and not y['picked'] and t-y['t']>=4 and y['quality']>=.35]
    event='hold'; paid=0.
    if arm=='queue':
        # Timer-driven direct transfer, with equivalent planned cost debited at each tick.
        plan={1:43 if episode==0 else 45,7:45,8:41}
        if episode>0: plan[2]=41
        if within in plan: paid=.19*math.radians(plan[within]); debit(n,paid); event='matched_cost'
        if within==6 and eligible:
            assert n['U']>=.85; paid=.1; debit(n,paid)
            c=eligible[0]; c['picked']=True; n['cargo']=copy.deepcopy(c); event='queue_copy'
            log['copy']=c['id']; log['qualification']=[t-c['t'],c['quality']]
        if within==9 and n['cargo']:
            paid=.2; debit(n,paid); log['presentation']=n['cargo']['id']; event=accept(n,n['cargo']); n['cargo']=None
    elif n['recovery']:
        step=min(45,n['recovery'],math.degrees(n['U']/.2)); paid=.2*math.radians(step)
        debit(n,paid); n['recovery']-=step; event='recover'
    elif n['mode']=='empty' and n['U']>=.8:
        step=min(45,88-n['angle'],math.degrees(n['U']/.19))
        paid=.19*math.radians(step); debit(n,paid); n['angle']+=step
        if abs(n['angle']-88)<1e-10: n['angle']=88.; n['mode']='at-y'
        event='seek'
    elif n['mode']=='at-y' and eligible and n['U']>=.85:
        c=eligible[0]; c['picked']=True; n['cargo']=copy.deepcopy(c)
        paid=.10; debit(n,paid); n['mode']='carrying'; event='pickup'
        log['copy']=c['id']; log['qualification']=[t-c['t'],c['quality']]
    elif n['mode']=='carrying':
        step=min(45,n['angle']-2,math.degrees(n['U']/.19))
        paid=.19*math.radians(step); debit(n,paid); n['angle']-=step
        if abs(n['angle']-2)<1e-10: n['angle']=2.; n['mode']='at-x'
        event='carry'
    elif n['mode']=='at-x' and n['U']>=.2:
        assert n['cargo'] is not None and n['angle']==2
        paid=.2; debit(n,paid); log['presentation']=n['cargo']['id']
        event='disconnected' if arm=='blocked' else accept(n,n['cargo'])
        n['cargo']=None; n['mode']='empty'
    # Each episode has one scheduled service. Do not seek a second time after settlement.
    assert abs(1+n['credit']-n['spent']-n['U'])<1e-9
    log.update(event=event,paid=paid,reserve=n['U'],angle=n['angle'],x=len(n['X']),
               y=[y['id'] for y in n['Y']])
    return log

def train(f,arm,record):
    nodes=[node() for _ in range(24)]
    parent='root'
    outcomes=[f['mapping'][i] for i,_ in f['train']]
    if arm=='shuffled': outcomes=[outcomes[j] for j in f['shuffle']]
    if arm=='donor': outcomes=[(x+f['shift'])%4 for x in outcomes]
    for e,(family,factor) in enumerate(f['train']):
        for w in range(1,11):
            # At tick ten the service window is closed. No second seek.
            # End-of-window age still advances exactly as for every other quiet tick.
            vals=[x*factor for x in f['cues'][family]] if w==1 else f['targets'][outcomes[e]] if w==2 else [None]*24
            logs=[]
            for j,n in enumerate(nodes):
                if w==10:
                    age(n,None); logs.append(dict(t=e*10+w,event='scheduled_hold',reserve=n['U'],angle=n['angle'],x=len(n['X']),y=[y['id'] for y in n['Y']]))
                else: logs.append(process(n,e*10+w,w,vals[j],arm,e))
            row=dict(seed=f['seed'],arm=arm,episode=e,tick=w,events=logs,parent=parent)
            parent=hashof(row); row['hash']=parent; record(row)
        record(dict(seed=f['seed'],arm=arm,episode=e,checkpoint=copy.deepcopy(nodes),parent=parent,digest=hashof(nodes)))
    expected=0 if arm=='blocked' else 16
    assert all(len(n['X'])==expected for n in nodes), (arm,[len(n['X']) for n in nodes])
    return nodes

def predictions(state,probe):
    out=[forecast(n,[v,v-n['base']]) for n,v in zip(state,probe)]
    return [p[0] for p in out],[p[1] for p in out]
def score(out,targets):
    if any(v is None for v in out): return None
    ds=[math.fsum((a-b)**2 for a,b in zip(out,y)) for y in targets]
    best=min(ds); winners=[i for i,d in enumerate(ds) if abs(d-best)<1e-10]
    return winners[0] if len(winners)==1 else None
def smoke():
    # Hand-authored constant event, never reads generated evaluation cases.
    n=node(); states=[]
    for t in range(1,10): states.append(process(n,t,t,2. if t==1 else -3. if t==2 else None,'intact',0))
    assert [s['event'] for s in states]==['seek','hold','hold','hold','hold','pickup','carry','carry','incorporated']
    assert abs(n['U']-.2722198003361899)<1e-9 and n['X'][0]['payload']==[[2.,2.],-3.]
    # Missing outcome never creates a pair; no attempts occur.
    m=node()
    for t in range(1,10): process(m,t,t,2. if t==1 else None,'intact',0)
    assert not m['X'] and not m['cargo']
    # Same cue with X removed has no prediction.
    assert forecast(dict(X=[]),[2,2])[0] is None and forecast(n,[2,2])[0]==-1.5
    # Comparator identical on one fixed service, and blocked store empty.
    for arm in ('queue','blocked'):
        m=node()
        for t in range(1,10): process(m,t,t,2. if t==1 else -3. if t==2 else None,arm,0)
        assert len(m['X'])==(arm=='queue') and abs(m['U']-n['U'])<1e-9
def main():
    a=argparse.ArgumentParser(); a.add_argument('--smoke',action='store_true'); a.add_argument('--output',type=pathlib.Path)
    args=a.parse_args()
    if args.smoke: smoke(); print('Four hand-authored engineering checks passed'); return
    if not args.output: a.error('Provide a new --output directory')
    root=args.output; root.mkdir(parents=True,exist_ok=False)
    fixtures=[fixture(seed) for seed in range(2026122101,2026122113)]
    (root/'fixtures.json').write_bytes(enc(fixtures))
    # All input and mapping schedules are fixed and hashed before reading any outcome.
    pre=dict(protocol=hashlib.sha256((P/'PROTOCOL.md').read_bytes()).hexdigest(),
             source=hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(),fixtures=hashof(fixtures))
    (root/'precommit.json').write_bytes(enc(pre))
    results=[]
    with (root/'receipts.jsonl.gz').open('wb') as rawfile, gzip.GzipFile(fileobj=rawfile,mode='wb',mtime=0,filename='') as receipt:
        def log(x): receipt.write(enc(x)+b'\n')
        for f in fixtures:
            trained={arm:train(f,arm,log) for arm in ARMS}
            common=trained['intact']; states={}
            for arm,xs in trained.items():
                states[arm]=copy.deepcopy(common)
                for state,source in zip(states[arm],xs): state['X']=copy.deepcopy(source['X'])
            states['empty']=copy.deepcopy(common)
            for n in states['empty']: n['X']=[]
            scores={arm:0 for arm in states}; scores['constant']=0
            swaps=0; eligible_swaps=0; probes=[]
            for family,factor in f['test']:
                probe=[v*factor for v in f['cues'][family]]
                committed={arm:predictions(st,probe) for arm,st in states.items()}
                log(dict(seed=f['seed'],probe=probe,committed=committed,stage='pre-score'))
                target=f['mapping'][family]; choices={arm:score(p[0],f['targets']) for arm,p in committed.items()}
                choices['constant']=0
                for arm,choice in choices.items(): scores[arm]+=choice==target
                if choices['intact']==target:
                    eligible_swaps+=1; swaps+=choices['donor']==(target+f['shift'])%4
                probes.append(dict(target=target,choices=choices))
            assert scores['constant']==2 and scores['empty']==scores['blocked']==0
            report=dict(seed=f['seed'],scores=scores,swaps=swaps,eligible_swaps=eligible_swaps,probes=probes,
                        comparative_win=scores['intact']>scores['queue'],gate=scores['intact']>max(scores['constant'],scores['shuffled']))
            results.append(report)
            print(f['seed'],scores,'donor swaps',swaps,'/',eligible_swaps,flush=True)
    summary=dict(worlds=results,wins=sum(r['gate'] for r in results),pass_gate=sum(r['gate'] for r in results)>=10,
                 x_swap_pass=all(r['swaps']==r['eligible_swaps'] for r in results),
                 totals={a:sum(r['scores'][a] for r in results) for a in results[0]['scores']})
    (root/'summary.json').write_bytes(enc(summary))
    print('SUMMARY', {k:v for k,v in summary.items() if k!='worlds'})
if __name__=='__main__': main()
