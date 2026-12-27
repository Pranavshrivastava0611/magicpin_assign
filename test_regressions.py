"""Run python3 -B test_regressions.py <seed dataset directory>."""
import sys,json
from pathlib import Path

from bot import Vera
root=Path(sys.argv[1])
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
    check('Customer refusal '+msg,r=='end',r)
for msg in ('1','Option 2 please','1 please'):
    r=reply(3,msg)
    check('Slot '+msg,('6 Nov' if '2' in msg else '5 Nov') in r,r)
r=reply(17,'YES')
check('Single-slot YES keeps offered time','3 May' in r,r)
for msg in ('Do not send this','Please don’t go ahead','Go ahead','No thanks'):
    r=reply(4,msg)
    check('Merchant '+msg,('Draft' in r if msg=='Go ahead' else r=='end'),r)
v,b=setup(3,'2026-11-07T10:00:00Z')
a=v.tick(b)['actions']
check('No past slots on Nov 7',not a or all(day not in a[0]['body'] for day in ('5 Nov','6 Nov')),a[0]['body'] if a else 'suppressed')
v,b=setup(3)
cid=v.data['trigger'][b['available_triggers'][0]]['customer_id']
c=v.data['customer'][cid]
v.push(dict(scope='customer',context_id=cid,version=2,payload=dict(c,consent={'scope':['recall_reminders'],'revoked_at':'2026-04-25T10:00:00Z'})))
a=v.tick(b)['actions']
check('Explicit revocation timestamp (extended schema)',not a,'sent' if a else 'suppressed')
v,b=setup(4)
status,_=v.push(dict(scope='merchant',context_id='empty',version=1,payload={}))
check('Reject empty merchant payload',status==400,status)
r=reply(3,'1',revoke=True)
check('Consent withdrawn during chat',r=='end',r)
v,b=setup(3,'2026-11-05T15:00:00Z')
a,=v.tick(b)['actions']
check('Only future times offered','5 Nov' not in a['body'] and '6 Nov' in a['body'],a['body'])
r=v.reply(dict(conversation_id=a['conversation_id'],merchant_id=a['merchant_id'],customer_id=a['customer_id'],message='YES',received_at='2026-11-07T10:00:00Z'))
check('Late acceptance of expired time','has passed' in r.get('body',''),r.get('body'))

# Verify the suggested action remains coherent from outreach through acceptance.
targets = {
    'regulation_change': ('IOPA', 'equipment'),
    'perf_dip': ('calls', 'Test Call'),
    'ipl_match_today': ('7:30 PM', 'pizza'),
    'winback_eligible': ('24', 'usual service'),
    'festival_upcoming': ('₹499', '₹99'),
    'active_planning_intent': ('20', '2,980'),
    'seasonal_perf_dip': ('5.2%', 'Trial Classes'),
    'supply_alert': ('AT2024-1102', 'AT2024-1108'),
    'gbp_unverified': ('720', 'code'),
}
for n in (2,4,6,9,10,13,14,16,18,21):
    v,b=setup(n)
    action,=v.tick(b)['actions']
    t=v.data['trigger'][action['trigger_id']]
    anchor,expected=('30 min','guardian consent') if n==16 else targets[t['kind']]
    r=v.reply(dict(conversation_id=action['conversation_id'],merchant_id=action['merchant_id'],
                   message='Yes, please',from_role='merchant',received_at=b['now'],turn_number=2))
    check(f"Follow-through for {t['kind']} ({n})",anchor in action['body'] and expected in r.get('body',''),r.get('body'))

v,_=setup(1)
mid=next(iter(v.data['merchant']))
r=v.reply(dict(conversation_id='standalone',merchant_id=mid,message="Ok lets do it. Whats next?",from_role='merchant',turn_number=2))
check('Standalone intent without a prior tick',r.get('action')=='send' and 'Draft' in r.get('body',''),r.get('body'))
print(f'{failed} failed')
sys.exit(bool(failed))
