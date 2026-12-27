"""Offline checks against the challenge generator's expanded directory."""
import json, sys, threading
from pathlib import Path
from http.client import HTTPConnection
from bot import HTTPServer, Handler, Vera, compose, allowed

root=Path(sys.argv[1])
db=Vera()
for scope in db.data:
    for path in (root/('categories' if scope=='category' else scope+'s')).glob('*.json'):
        obj=json.loads(path.read_text())
        push=dict(scope=scope,context_id=path.stem,version=1,payload=obj)
        assert db.push(push)[0]==200
D=db.data
assert sum(map(len,D.values()))==355
results={}
for tid,t in D['trigger'].items():
    m=D['merchant'][t['merchant_id']]
    c=D['customer'].get(t.get('customer_id'))
    cat=D['category'][m['category_slug']]
    row=compose(cat,m,t,c)
    assert row==compose(cat,m,t,c)
    assert row['body'] and 'None' not in row['body'] and 'placeholder' not in row['body']
    assert (row['send_as']=='vera')==(c is None)
    results[tid]=row
pairs=json.loads((root/'test_pairs.json').read_text())['pairs']
rows=[json.loads(x) for x in Path('submission.jsonl').read_text().splitlines()]
assert len(rows)==30 and rows==[dict(test_id=p['test_id'],**results[p['trigger_id']]) for p in pairs]
print('100 deterministic compositions and 30 matching submission rows')
tick=dict(now='2026-04-26T10:00:00Z',available_triggers=list(results))
sent=[]
for _ in range(6):
    actions=db.tick(tick)['actions']
    assert len(actions)<=20
    sent.extend(actions)
assert len(sent)>20 and len({(x['merchant_id'],x['customer_id']) for x in sent})==len(sent)
for a in sent:
    if a['customer_id']:
        assert allowed(D['customer'][a['customer_id']],D['trigger'][a['trigger_id']]['kind'])
assert not db.tick(dict(tick,now='2030-01-01T00:00:00Z'))['actions']
print(len(sent),'eligible recipients, cap, suppression, consent and expiry passed')
server=HTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
def call(path,b=None,expected=200):
    conn=HTTPConnection(*server.server_address,timeout=3)
    conn.request('GET' if b is None else 'POST','/v1/'+path,json.dumps(b) if b is not None else None)
    r=conn.getresponse()
    assert r.status==expected,(path,r.status)
    return json.loads(r.read())
assert call('healthz')['status']=='ok' and call('metadata')['model']
call('context',{},400)
t=next(t for t in D['trigger'].values() if t['kind']=='perf_dip' and 'metric' in t['payload'])
mid=t['merchant_id']
m=D['merchant'][mid]
for scope,key in [('category',m['category_slug']),('merchant',mid),('trigger',t['id'])]:
    b=dict(scope=scope,context_id=key,payload=D[scope][key],version=1)
    assert call('context',b)==call('context',b)
updated=dict(t,payload=dict(t['payload'],delta_pct=-.37))
call('context',dict(b,version=2,payload=updated))
call('context',b,409)
a,=call('tick',tick)['actions']
assert '-37%' in a['body'] and not call('tick',tick)['actions']
def reply(msg):
    return call('reply',dict(conversation_id=a['conversation_id'],merchant_id=mid,message=msg))
assert reply('busy')['action']=='wait'
assert 'Draft' in reply('ok lets do it')['body']
assert reply('STOP')['action']=='end' and reply('yes')['action']=='end'
call('teardown',{})
assert not any(call('healthz')['contexts_loaded'].values())
server.shutdown()
server.server_close()
print('HTTP, version replacement, wait, action, opt-out and teardown passed')
