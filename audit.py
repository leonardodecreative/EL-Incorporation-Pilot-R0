"""Independently check recorded receipts, scores and evidence provenance."""
import gzip, json, hashlib, math, collections, pathlib
def enc(x): return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(x): return hashlib.sha256(enc(x)).hexdigest()
p=pathlib.Path(__file__).parent
d=p/'evidence'
fs=json.loads((d/'fixtures.json').read_text()); pre=json.loads((d/'precommit.json').read_text())
assert digest(fs)==pre['fixtures']
for f,k in [('PROTOCOL.md','protocol'),('run.py','source')]:
    assert hashlib.sha256((p/f).read_bytes()).hexdigest()==pre[k]
parent={}; counts=collections.Counter(); checkpoint_counts=collections.Counter(); scores=collections.Counter(); errors=collections.defaultdict(list); unknown=collections.Counter(); misses=[]; idx=collections.Counter()
by_seed={f['seed']:f for f in fs}
summary=json.loads((d/'summary.json').read_text())
swaps=0; swap_targets=0
with gzip.open(d/'receipts.jsonl.gz','rt') as f:
    for l in f:
        r=json.loads(l); seed=r['seed']
        if 'checkpoint' in r:
            key=(seed,r['arm']); assert r['parent']==parent[key]
            assert r['digest']==digest(r['checkpoint'])
            target=0 if key[1]=='blocked' else r['episode']+1
            for n in r['checkpoint']:
                assert len(n['X'])==target
                assert abs(1+n['credit']-n['spent']-n['U'])<1e-9
            checkpoint_counts[key]+=1
        elif 'hash' in r:
            key=(seed,r['arm']); h=r.pop('hash')
            assert r['parent']==parent.get(key,'root') and digest(r)==h
            parent[key]=h
            for n in r['events']:
                counts[n['event']]+=1
                assert n['reserve']>=-1e-9
                if n['event']=='incorporated': assert 'presentation' in n and n['paid']==.2
                if n['event']=='pickup': assert n['qualification'][0]>=4 and n['qualification'][1]>=.35 and n['opening']>=.85
        else:
            fixture=by_seed[seed]; i=idx[seed]; family,factor=fixture['test'][i]; idx[seed]+=1
            assert r['probe']==[x*factor for x in fixture['cues'][family]]
            target=fixture['mapping'][family]
            row={}
            for arm,(vec,support) in r['committed'].items():
                if any(v is None for v in vec):
                    unknown[arm]+=1; row[arm]=None; continue
                assert min(support)>=1
                ds=[math.fsum((v-y)**2 for v,y in zip(vec,pat)) for pat in fixture['targets']]
                errors[arm].append(ds[target]); win=[j for j,k in enumerate(ds) if abs(k-min(ds))<1e-10]
                choice=win[0] if len(win)==1 else None; row[arm]=choice
                scores[arm]+=choice==target
                if arm=='intact' and choice!=target: misses.append(dict(seed=seed,probe=i,target=target,choice=choice,distances=ds))
            row['constant']=0
            expected=next(w for w in summary['worlds'] if w['seed']==seed)['probes'][i]
            assert expected==dict(target=target,choices=row)
            if row['intact']==target:
                swap_targets+=1; swaps+=row['donor']==(target+fixture['shift'])%4
assert len(parent)==60 and len(checkpoint_counts)==60 and min(checkpoint_counts.values())==max(checkpoint_counts.values())==16
assert all(v==8 for v in idx.values()) and len(idx)==12
assert scores['intact']==summary['totals']['intact'] and scores['queue']==summary['totals']['queue']
assert swaps==swap_targets==95
assert sum(counts.values())==230400
assert counts['incorporated']==12*4*16*24
print(json.dumps(dict(checkpoint_count=sum(checkpoint_counts.values()),node_ticks=sum(counts.values()),events=counts,
                      scores=scores,abstentions=unknown,donor_correct=swaps,donor_tested=swap_targets,
                      mean_squared_error_per_vector={k:sum(v)/len(v) for k,v in errors.items()},misses=misses),indent=2))
