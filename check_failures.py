"""Run from the project root with python3 -B check_failures.py [dataset directory]."""
import sys,json
from pathlib import Path
from bot import Vera
root=Path(sys.argv[1] if len(sys.argv)>1 else Path(__file__).resolve().parent/'dataset')
def setup(n,now='2026-04-26T10:00:00Z'):
    v=Vera()
    for s,key in [('merchant','merchant_id'),('customer','customer_id'),('trigger','id')]:
        for o in json.loads((root/(s+'s_seed.json')).read_text())[s+'s']:
            v.push(dict(scope=s,context_id=o[key],version=1,payload=o))
    for f in (root/'categories').glob('*.json'):
        v.push(dict(scope='category',context_id=f.stem,version=1,payload=json.loads(f.read_text())))
    tid=next(t for t in v.data['trigger'] if t.startswith(f'trg_{n:03}_'))
    return v,dict(now=now,available_triggers=[tid])
failed=0
def check(label,ok,actual):
    global failed
    failed+=int(not ok)
    print(('PASS' if ok else 'FAIL'),label,'—',actual)
def reply(n,msg,revoke=False):
    v,b=setup(n)
    a,=v.tick(b)['actions']
    cid=a['customer_id']
    if revoke:
        c=v.data['customer'][cid]
        v.push(dict(scope='customer',context_id=cid,version=2,payload=dict(c,consent={'scope':[]},preferences={'reminder_opt_in':False})))
    r=v.reply(dict(conversation_id=a['conversation_id'],merchant_id=a['merchant_id'],customer_id=cid,from_role='customer' if cid else 'merchant',message=msg,turn_number=2,received_at=b['now']))
    return r.get('body',r['action'])
for msg in ('No thanks','Nahi','Cancel','STOP'):
    r=reply(3,msg)
    check('Customer refusal '+msg,r=='end' or 'preferred day' not in r,r)
for msg in ('1','Option 2 please','1 please'):
    r=reply(3,msg)
    check('Slot '+msg,('6 Nov' if '2' in msg else '5 Nov') in r,r)
r=reply(17,'YES')
check('Single-slot YES keeps offered time','3 May' in r,r)
for msg in ('Do not send this','Please don’t go ahead','Go ahead','No thanks'):
    r=reply(4,msg)
    check('Merchant '+msg,('Draft' in r)==(msg=='Go ahead'),r)
v,b=setup(3,'2026-11-07T10:00:00Z')
a=v.tick(b)['actions']
check('No past slots on Nov 7',not a or '5 Nov' not in a[0]['body'],a[0]['body'] if a else 'suppressed')
v,b=setup(3)
cid=v.data['trigger'][b['available_triggers'][0]]['customer_id']
c=v.data['customer'][cid]
v.push(dict(scope='customer',context_id=cid,version=2,payload=dict(c,consent={'scope':['recall_reminders'],'revoked_at':'2026-04-25T10:00:00Z'})))
a=v.tick(b)['actions']
check('Explicit revocation timestamp (extended schema)',not a,'sent' if a else 'suppressed')
v,b=setup(4)
status,_=v.push(dict(scope='merchant',context_id='empty',version=1,payload={}))
check('Reject empty merchant payload',status==400,status)
print(f'{failed} failed')
sys.exit(bool(failed))
