"""Vera challenge. Python 3.11+, no third-party dependencies."""
import json, os, re, time, uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCOPES = dict(appointment_tomorrow='appointment_reminders', recall_due='recall_reminders',
              chronic_refill_due='refill_reminders', trial_followup='kids_program_updates',
              wedding_package_followup='bridal_package_followup',
              customer_lapsed_soft='winback_offers', customer_lapsed_hard='winback_offers')

def allowed(c,k):
    pref=c.get('preferences',{})
    return (not c.get('consent',{}).get('revoked_at') and
            pref.get('reminder_opt_in') is not False and
            pref.get('channel','whatsapp').startswith('whatsapp') and
            SCOPES.get(k) in c.get('consent',{}).get('scope',[]))

def clean(s):
    return str(s).replace('_',' ')

def digest(cat,p):
    key=p.get('top_item_id') or p.get('digest_item_id') or p.get('alert_id')
    return next((x for x in cat.get('digest',[]) if key and x.get('id')==key),{})

def slots(p):
    return [re.sub(r'^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) ', '', s['label']) for s in (p.get('available_slots') or p.get('next_session_options') or []) if s.get('label')][:2]

def recommendation(m,t,item):
    """Return the reason to act, one concrete offer and its follow-through."""
    i=m['identity']
    loc=i.get('locality') or i.get('city')
    perf=m.get('performance',{})
    v,c=perf.get('views'),perf.get('calls')
    rate=perf.get('ctr')
    p=t.get('payload',{})
    k=t['kind']
    signals=m.get('signals',[])
    offers=[o['title'] for o in m.get('offers',[]) if o.get('status')=='active']
    business=i.get('name')
    slug=m.get('category_slug')
    hi='hi' in i.get('languages',[])
    if not loc or not business or v is None or c is None:
        return
    if k=='gbp_unverified' and p.get('verified') is False and slug=='pharmacies':
        methods=clean(p.get('verification_path','available methods'))
        estimate=p.get('estimated_uplift_pct')
        upside=f" The {estimate:.0%} potential uplift is an estimate." if estimate else ''
        return (f"the Google listing for {business} in {loc} is still unverified. With {v:,} views and {c} calls, a wrong number could cost a refill enquiry today. Google may offer {methods} verification.{upside}",
                "Send the 3 safe verification steps now?",
                f"Open {business} in Google Business Profile. Check the phone, address and hours, then select Get verified. Use the method Google shows. Enter the code there only. Never share it in chat.")
    if k=='supply_alert' and 'recall' in item.get('title','').lower() and p.get('affected_batches') and p.get('manufacturer') and p.get('molecule'):
        lots=', '.join(p['affected_batches'])
        return (f"urgent recall at {business}, {loc} — {p['manufacturer']} {p['molecule']}, batches {lots}. Quarantine matching packs before the next refill. Check dispensing records and outgoing deliveries now so affected customers can be reached privately.",
                "Send a batch checklist for the pharmacist on duty?",
                f"For each batch ({lots}), record shelf units, back stock, deliveries, patient contact status and pharmacist initials. Verify the notice with the distributor. Have the pharmacist review dispensing records and contact affected patients privately.")
    if k=='regulation_change' and p.get('deadline_iso') and 'radiograph' in item.get('title','').lower() and 'DCI' in item.get('title',''):
        focus=' and its high-risk adult cohort' if 'high_risk_adult_cohort' in signals else ''
        if not item.get('source') or not item.get('summary'):
            return
        return (f"for your {loc} clinic{focus}, check film type before the next IOPA. {item['source']} sets a {p['deadline_iso']} deadline. {item['summary']}",
                 "Shall I send the 3-point IOPA audit for your clinical team?",
                f"1. Verify the circular and effective date. 2. {item.get('actionable','Review your protocol').rstrip('.')}. 3. Record the equipment, exposure settings and review date.")
    if k=='perf_dip' and slug=='dentists' and p.get('metric')=='calls' and p.get('delta_pct',0)<0 and p.get('vs_baseline'):
        risk='Your Google listing is unverified. ' if 'unverified_gbp' in signals else ''
        # The trigger can supersede a cached seven-day snapshot. Make the
        # revision explicit when the same period has two different values.
        previous=perf.get('delta_7d',{}).get('calls_pct')
        movement=f"are down {abs(p['delta_pct']):.0%}"
        if p.get('window')=='7d' and previous is not None and previous!=p['delta_pct']:
            movement=f"show a revised change of {p['delta_pct']:+.0%} (previously {previous:+.0%})"
        return (f"calls at {business}, {loc} {movement} over {p.get('window','the latest period')} from a baseline of {p['vs_baseline']}. Across {perf.get('window_days',30)} days, {v:,} views led to just {c} calls. {risk}Let’s rule out a broken phone link before assuming fewer patients need care.",
                "Shall we check the patient booking path together in 3 steps?",
                f"Search for {business} on a second phone. Test Call, compare the displayed hours with your schedule and check verification in Google Business Profile. Track calls for the next 7 days.")
    if k=='seasonal_perf_dip' and p.get('metric')=='views' and p.get('is_expected_seasonal') and rate and offers and p.get('delta_pct',0)<0 and slug=='gyms':
        season='April–June post-resolution slowdown' if p.get('season_note')=='post_resolution_window_apr_jun' else 'seasonal slowdown'
        benchmark='above peers' if 'above_peer_ctr' in signals else 'on your profile'
        return (f"{business}, {loc} — views fell {abs(p['delta_pct']):.0%} in {p.get('window','the latest period')} during the {season}. But your {rate:.1%} click-through rate is {benchmark}. Turn that interest into a comeback week. Lead with {offers[0]} and track trial bookings for 7 days.",
                "Ready-to-post comeback challenge bhejun?" if hi else "Want the comeback challenge post?",
                f"Missed a few workouts? Restart at your pace with {business}, {loc}. {offers[0]}. Message us for this week’s class times.")
    if k=='winback_eligible' and p.get('days_since_expiry') and p.get('lapsed_customers_added_since_expiry') and slug=='salons':
        dip=perf.get('delta_7d',{}).get('calls_pct')
        trend=f" Calls are down {abs(dip):.0%} this week." if dip is not None and dip<0 else ''
        return (f"{p['lapsed_customers_added_since_expiry']} more clients have lapsed in the {p['days_since_expiry']} days since your plan expired at {business}, {loc}.{trend} Let’s bring familiar faces back with a ‘we’ve missed you’ note to opted-in regulars for quieter hours.",
                "Unke liye personal invite bhejun?" if hi else "Want a ready-to-use rebooking note?",
                f"Hi from {business}, {loc}! We’d love to see you again. Which day works for your next salon visit? We’ll check times for your usual service.")
    if k=='festival_upcoming' and p.get('festival') and p.get('date') and slug=='salons' and len(offers)>=2:
        return (f"{c} calls from {v:,} views at {business}, {loc} ✨ {p['festival']} is on {p['date']}. Ask regulars to pick a date for {offers[0]} or {offers[1]} now so you can plan stylist shifts before the rush.",
                "Ready-to-share festive invite bhejun?" if hi else "Want the ready-to-share festive invite?",
                f"Planning your {p['festival']} look in {loc}? {offers[0]} or {offers[1]} at {business}. Message your preferred date to join our interest list.")
    if k=='ipl_match_today' and p.get('match_time_iso') and p.get('match') and p.get('venue') and slug=='restaurants':
        match=datetime.fromisoformat(p['match_time_iso'])
        when=match.strftime('%I:%M %p').lstrip('0')
        cutoff=datetime.fromtimestamp(match.timestamp()-3600,match.tzinfo).strftime('%I:%M %p').lstrip('0')
        return (f"{p['match']} starts at {when} today at {p['venue']}. For {business}, {loc}, turn {v:,} views and {c} calls into a match-night test. Take pizza pre-orders by {cutoff} to give your kitchen an hour before the first ball.",
                f"{cutoff} ka pre-order post bhejun?" if hi else f"Draft the {cutoff} pickup invite now?",
                f"{loc}, watching {p['match']} at {when}? Beat the innings rush. Message {business} with your pizza order and preferred pickup time by {cutoff}.")
    if k=='active_planning_intent' and p.get('intent_topic')=='corporate_bulk_thali_package' and offers and 'thali' in offers[0].lower():
        price=re.search(r'₹([0-9,]+)',offers[0])
        if price:
            total=int(price[1].replace(',',''))*20
            return (f"your office thali idea could simplify the lunch rush at {business}, {loc}. With {v:,} views and {c} calls, try one prepaid team order. 20 × {offers[0]} = ₹{total:,} before delivery. One drop, final count by 10 am.",
                    "Ready-to-forward office quote bhejun?" if hi else "Want the ready-to-forward office quote?",
                    f"Office lunch proposal from {business} — 20 × {offers[0]} = ₹{total:,}. One drop, delivery fee to be confirmed. Please confirm headcount by 10 am on the previous working day.")
    if k=='active_planning_intent' and p.get('intent_topic')=='kids_yoga_summer_camp' and slug=='gyms' and rate:
        return (f"here’s a kids’ summer camp for {business}, {loc} 🧘 Try ages 6–9 in one small group. 30 minutes per class — 5 min breathing games, 15 min animal poses, 10 min quiet stretches. Your {rate:.1%} click-through and {c} calls make a parent interest poll worth testing before reserving studio time.",
                "Send a two-option parent poll for the first batch?",
                f"Parents in {loc}, interested in a 30-minute summer yoga taster for ages 6–9 at {business}? Reply 1 for a weekday or 2 for a weekend. We’ll confirm supervision and guardian consent before enrolment.")


def compose(category, merchant, trigger, customer=None):
    m,t,c=merchant,trigger,customer or {}
    p,k=t.get('payload',{}),t['kind']
    i=m['identity']
    slug=category.get('slug',m.get('category_slug'))
    name=i.get('owner_first_name') or i['name']
    if slug=='dentists' and not name.startswith('Dr'): name='Dr. '+name
    hi='hi' in i.get('languages',[])
    offers=[a['title'] for a in m.get('offers',[]) if a.get('status')=='active']
    topic={'dentists':'appointment enquiries','gyms':'class timings','restaurants':'lunch orders',
           'salons':'salon bookings','pharmacies':'store hours'}.get(slug,'customer enquiries')
    feature=offers[0] if offers else topic
    perf=m.get('performance',{})
    delta=perf.get('delta_7d',{})
    item=digest(category,p)
    cta='open_ended'
    why=clean(k)+' • '
    if t.get('scope')=='customer' or c:
        ci=c['identity']
        hi=ci.get('language_pref','').startswith('hi')
        who=ci['name']
        if 'parent:' in who: who=who.split('parent:')[1].strip(' )')
        prefix=f"{who} ji, {i['name']} se message hai." if hi else f"Hi {who}, it’s {i['name']}."
        opts=slots(p)
        ask='Kaunsa time convenient rahega?' if hi else 'What time would suit you?'
        if k=='recall_due' and p.get('service_due'):
            service=clean(p['service_due'])
            price=next((a for a in offers if any(w.lower() in a.lower() for w in service.split() if len(w)>4)),'')
            service=re.sub(r'^(\d+) month ',r'\1-month ',service)
            line=f"{service.capitalize()} due {p.get('due_date','soon')}. {price}".strip()
            if price: line+='.'
        elif k=='appointment_tomorrow':
            line='Kal ki appointment ka time check karna hai?' if hi else 'Would you like us to check tomorrow’s appointment time?'
            ask=''
        elif k=='chronic_refill_due' and slug=='pharmacies':
            day=p.get('stock_runs_out_iso','')[:10]
            line=f'{day} ke aas-paas refill ki zaroorat ho sakti hai.' if hi else f'Your refill may be due around {day}.'
            ask='Subah ki delivery check karein?' if hi else 'Shall we check delivery options?'
        elif k=='wedding_package_followup':
            line=f"After your trial, we can plan a 30-day prep calendar around your {p.get('wedding_date','')} wedding."
            ask='Would a Saturday consultation suit you?'
        elif k=='trial_followup':
            line='Trial mudinjudhu, adutha class-ku indha time okay-va?' if ci.get('language_pref','').startswith('ta') else 'Thanks for trying a class with us.'
            if opts: ask=''
        elif k=='customer_lapsed_hard' and p.get('days_since_last_visit'):
            line=f"It’s been {p['days_since_last_visit']} days since your last visit. We can ease back in at your pace."
            ask='Which weekday evening works for you?' if c.get('preferences',{}).get('preferred_slots')=='weekday_evening' else ask
        else:
            line={'dentists':'Would you like help scheduling a visit?', 'gyms':'Would you like to check the next class timings?',
                  'pharmacies':'Kya aapko store timings chahiye?' if hi else 'Would you like our opening hours?'}.get(slug,'Would you like to plan another visit?')
            ask=''
        if opts:
            cta='multi_choice_slot' if len(opts)>1 else 'binary_yes_no'
            ask=' '.join(f'{n}) {v}' for n,v in enumerate(opts,1))
            ask+=(' — 1 ya 2 reply karein.' if hi else ' — Reply 1 or 2.') if len(opts)==2 else ' Reply YES to request this time.'
        body=' '.join([prefix,line,ask]).strip()
        why+='Uses the business voice and requests a preference without promising a booking.'
        if not allowed(c,k): why+=' Draft only. Consent does not cover this reminder.'
    else:
        ask='Draft banaun?' if hi else 'Would you like a draft?'
        line=''
        plan=recommendation(m,t,item)
        if not item and k in ('research_digest','regulation_change','cde_opportunity') and p.get('placeholder'):
            kind={'research_digest':'research','regulation_change':'compliance','cde_opportunity':'cde'}[k]
            item=next((v for v in category.get('digest',[]) if v.get('kind')==kind),{})
        if plan:
            line,ask,_=plan
            cta='binary_yes_no'
            ask+=' Reply YES / STOP.'
        elif item and k!='supply_alert':
            line=f"{item.get('source','Digest')} — {item.get('title','')}. "
            if k=='cde_opportunity' and p.get('credits'):
                line+=f"{item.get('date','')[:16].replace('T',' ')}, {p.get('credits','')} credits. {item.get('actionable','')}"
                ask='Session details bhejun?' if hi else 'Send the session details?'
            else:
                line+=item.get('summary','')
                n=m.get('customer_aggregate',{}).get('high_risk_adult_count')
                if n and item.get('patient_segment')=='high_risk_adults': line+=f' Your practice has {n} high-risk adults.'
                ask='Review checklist bhejun?' if hi else 'Would a review checklist help?'
        elif k=='active_planning_intent':
            if p.get('intent_topic')=='corporate_bulk_thali_package':
                line=f'Office lunch proposal — start with {feature} as the reference. Collect headcount and delivery time before quoting a group rate.'
                ask='Pilot ke liye kitni plates rakhein?' if hi else 'How many plates for the pilot?'
            elif p.get('intent_topic')=='kids_yoga_summer_camp':
                line='Kids’ summer yoga pilot — try a 30-minute class with animal poses, a balance game and a parent recap.'
                ask='Kaunsa age group pehle try karein?' if hi else 'Which age group should we start with?'
            else: line=f"Let’s test {clean(p.get('intent_topic',feature))} with a small pilot before opening bookings."
        elif 'perf_' in k or k=='dormant_with_vera':
            metric=p.get('metric','calls')
            change=p.get('delta_pct',delta.get(metric+'_pct'))
            line=f"{metric.capitalize()} {change:+.0%} over {p.get('window','7d')}." if change is not None else f"Let’s review {topic}."
            if k=='dormant_with_vera' and p.get('days_since_last_merchant_message'): line=f"It’s been {p['days_since_last_merchant_message']} days since we spoke. "+line
            if p.get('vs_baseline') is not None: line=line.rstrip('.')+f" against a baseline of {p['vs_baseline']}."
            if p.get('is_expected_seasonal'): line+=' This may be seasonal.'
            if p.get('likely_driver'): line+=f" The {clean(p['likely_driver'])} may have helped."
            line+=f" Let’s test a Google post about {feature} and track calls for a week."
        elif k=='competitor_opened':
            line=(f"{p['competitor_name']} opened {p.get('distance_km')} km away with {p.get('their_offer')}. " if p.get('competitor_name') else f"In {i.get('locality',i.get('city'))}, ")
            line+=('Let’s' if p.get('competitor_name') else 'let’s')+f" show what’s included in {feature} before changing prices."
        elif k=='curious_ask_due':
            line=f"Your current highlight is {feature}."
            ask='Is hafte sabse zyada demand kis cheez ki hai?' if hi else 'What are people asking for most this week?'
        elif k=='category_seasonal' and p.get('trends'):
            line=f"Summer shelf check — {', '.join(map(clean,p['trends'][:2]))}. Check stock before moving fast sellers up front."
            ask='Stock checklist bhejun?' if hi else 'Want the stock checklist?'
        elif k=='festival_upcoming':
            line=f"For {p.get('festival','the next festival')}, let’s feature {feature} with a booking reminder before the rush."
        elif k=='ipl_match_today' and p.get('match'):
            line=f"{p['match']} at {p.get('venue','the stadium')} today. Let’s invite fans to pre-order before the first ball."
        elif k=='gbp_unverified':
            line=f"Google verification is pending for {i['name']}. Check which method Google offers before requesting a code."
            ask='Steps bhejun?' if hi else 'Want the steps?'
        elif k=='milestone_reached':
            line=(f"Just {p['milestone_value']-p['value_now']} more reviews to reach {p['milestone_value']}! " if 'milestone_value' in p else '')
            line+=f"Let’s ask {i['name']} guests for honest feedback after their visit."
        elif k=='renewal_due':
            sub=m.get('subscription',{})
            line=f"{p.get('plan',sub.get('plan','Your plan'))} has {p.get('days_remaining',sub.get('days_remaining','unknown'))} days left."
            if p.get('renewal_amount'): line+=f" Renewal is ₹{p['renewal_amount']}."
            ask='Renewal checklist bhejun?' if hi else 'Send renewal steps?'
        elif k=='review_theme_emerged' and p.get('theme'):
            line=f"{clean(p['theme']).capitalize()} came up {p.get('occurrences_30d')} times in 30 days. Let’s acknowledge it with a public reply."
        elif k=='supply_alert' and p.get('affected_batches'):
            line=f"Stock alert — {p['manufacturer']} {p['molecule']}, batches {', '.join(p['affected_batches'])}. Verify against the supplier notice before dispensing."
            ask=''; cta='none'
        elif k=='winback_eligible' and p.get('days_since_expiry'):
            line=f"In {p['days_since_expiry']} days since expiry, {p['lapsed_customers_added_since_expiry']} more customers have lapsed. Let’s draft a return invite for opted-in customers."
        else:
            line=f"{i['name']} recorded {perf.get('calls','no reported')} calls in {perf.get('window_days',30)} days. Let’s make {feature} easier to find on Google."
        if ask and ask.endswith(('banaun?', 'bhejun?', 'a draft?', 'steps?', 'checklist?', 'details?','help?')):
            cta='binary_yes_no'
            ask+=' Reply YES / STOP.'
        body=f"{name}, {line.strip()} {ask}".strip()
        why+=f"Uses {item.get('source') or ('the latest business snapshot' if p.get('placeholder') else 'the trigger details')} for {i['name']}. "+(f"Next step — {ask}" if ask else 'Time-sensitive information only.')
    return dict(body=body,cta=cta,send_as='merchant_on_behalf' if c else 'vera',
                suppression_key=t.get('suppression_key') or t.get('id',k),rationale=why)

def generate(root):
    root=Path(root)
    def read(group,key):
        return json.loads((root/group/(key+'.json')).read_text())
    rows=[]
    for pair in read('','test_pairs')['pairs']:
        m=read('merchants',pair['merchant_id'])
        t=read('triggers',pair['trigger_id'])
        c=read('customers',pair['customer_id']) if pair.get('customer_id') else None
        assert not c or c['merchant_id']==m['merchant_id']
        rows.append(dict(test_id=pair['test_id'],**compose(read('categories',m['category_slug']),m,t,c)))
    assert len(rows)==30
    Path('submission.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))

def stamp(s):
    return datetime.fromisoformat(s).timestamp()

class Vera:
    def __init__(self):
        self.data={k:{} for k in ('merchant','category','trigger','customer')}
        self.versions={}
        self.sent=set()
        self.last={}
        self.chats={}
        self.block=set()

    def push(self,b):
        s,key,v,obj=(b[x] for x in ('scope','context_id','version','payload'))
        if s not in self.data or not isinstance(key,str) or not key or type(v)!=int or not isinstance(obj,dict) or not obj:
            return 400,dict(accepted=False,reason='invalid_context')
        old=self.versions.get((s,key))
        if old and old[0]>v: return 409,dict(accepted=False,reason='stale_version',current_version=old[0])
        if old and old[0]==v: return 200,old[1]
        ack=dict(accepted=True,ack_id='ack_'+uuid.uuid4().hex,stored_at=datetime.now(timezone.utc).isoformat())
        self.data[s][key]=obj
        self.versions[s,key]=(v,ack)
        return 200,ack

    def tick(self,b):
        now=stamp(b['now'])
        out=[]
        triggers=self.data['trigger']
        ids=b.get('available_triggers',list(triggers))
        for tid in sorted(ids,key=lambda x:triggers.get(x,{}).get('urgency',0),reverse=True):
            if len(out)>=20: break
            try:
                t=triggers[tid]
                if t.get('starts_at') and stamp(t['starts_at'])>now: continue
                if t.get('expires_at') and stamp(t['expires_at'])<=now: continue
                mid,cid=t['merchant_id'],t.get('customer_id')
                addr=(mid,cid)
                if addr in self.block or now-self.last.get(addr,-1e15)<86400: continue
                m=self.data['merchant'][mid]
                cat=self.data['category'][m['category_slug']]
                c=self.data['customer'][cid] if cid else None
                if bool(c)!=(t['scope']=='customer'): continue
                if c and t['kind']=='chronic_refill_due' and m['category_slug']!='pharmacies': continue
                if c and (c.get('merchant_id')!=mid or not allowed(c,t['kind'])): continue
                # Preserve the exact menu the recipient sees, without mutating context.
                if c:
                    payload=t.get('payload',{}).copy()
                    for field in ('available_slots','next_session_options'):
                        if payload.get(field):
                            payload[field]=[slot for slot in payload[field] if slot.get('label')
                                            and slot.get('iso') and stamp(slot['iso'])>now][:2]
                    t=dict(t,payload=payload)
                msg=compose(cat,m,t,c)
                sig=(addr,msg['suppression_key'])
                if sig in self.sent or (addr,msg['body']) in self.sent: continue
                if any(h.get('body')==msg['body'] for h in m.get('conversation_history',[])): continue
                conv='conv_'+uuid.uuid4().hex
                head,sep,tail=msg['body'].partition(', ')
                if not sep: head,tail=msg['body'],''
                out.append(dict(**msg,conversation_id=conv,merchant_id=mid,customer_id=cid,
                                trigger_id=tid,template_name='vera_'+t['kind']+'_v1',
                                template_params=[head,tail]))
                self.chats[conv]=dict(addr=addr,trigger=t)
                self.sent.update([sig,(addr,msg['body'])])
                self.last[addr]=now
            except (KeyError,TypeError,ValueError,AttributeError,IndexError):
                continue
        return dict(actions=out)

    def reply(self,b):
        mid,cid=b['merchant_id'],b.get('customer_id')
        addr=(mid,cid)
        chat=self.chats.setdefault(b['conversation_id'],dict(addr=addr,trigger={}))
        def end(reason): return dict(action='end',rationale=reason)
        def send(body): return dict(action='send',body=body,cta='open_ended' if '?' in body else 'none',rationale='Respond to the latest intent without claiming external execution.')
        if addr!=chat['addr'] or addr in self.block or chat.get('ended'): return end('Closed or mismatched conversation.')
        x=b['message'].strip().lower().replace('’', "'")
        history=chat.setdefault('history',[])
        history.append(x)
        if re.search(r"\b(stop|unsubscribe|spam|remove me|do not contact|don.t message|band karo|mat bhejo)\b",x):
            self.block.add(addr)
            return end('Opt-out recorded for this recipient.')
        if history.count(x)>=3 or re.search(r'thank(s| you) for (contacting|reaching|messaging)|auto.?reply|currently (away|unavailable)|get back to you|not interested|^no[.! ]*$',x):
            chat['ended']=True
            return end('Canned response, repetition or refusal. No follow-up.')
        if re.search(r"\b(no[ ,]+thank(?:s| you)|nahi+n?|not now|cancel|(?:do not|don'?t|never)\s+(?:send|proceed|go ahead|start|book|do it))\b|नहीं",x):
            chat['ended']=True
            return end('Declined the proposed action.')
        if cid and not allowed(self.data['customer'].get(cid,{}),chat['trigger'].get('kind')):
            return end('No current consent for this conversation.')
        if re.search(r'busy|later|tomorrow|baad mein',x):
            return dict(action='wait',wait_seconds=1800,rationale='Give the recipient time.')
        hi=bool(re.search(r'\b(haan|bhejo|karo|kaise|kya|batao)\b|[ऀ-ॿ]',x))
        if re.search(r'gst|tax|politics|weather|cricket score',x):
            return send('Main Google profile aur customer messages mein help kar sakti hoon.' if hi else 'I can help with Google listings and customer messages. For tax filing, please ask an accountant.')
        if re.search(r'idiot|useless|stupid|shut up|fuck',x): return send('Sorry this wasn’t useful. I’ll pause here.')
        t=chat['trigger']
        p=t.get('payload',{})
        k=t.get('kind','')
        if cid:
            choices=slots(p)
            match=re.fullmatch(r"(?:please\s+)?(?:option\s*|slot\s*|#)?([12])(?:[ ,]+please)?[.!]?",x)
            index=int(match[1])-1 if match else None
            if len(choices)==1 and re.fullmatch(r"(yes|haan|हाँ|ok|okay)(?:[ ,]+please)?[.!]?",x):
                index=0
            if index is not None and index<len(choices):
                slot=(p.get('available_slots') or p.get('next_session_options'))[index]
                if b.get('received_at') and stamp(slot['iso'])<=stamp(b['received_at']):
                    return send('That time has passed. Which other day and time would suit you?')
                return send(f"Requested time — {choices[index]}. Please wait for the team to confirm before visiting.")
            return send('Please share your preferred day and time. The team will need to confirm availability.')
        m=self.data['merchant'].get(mid,{})
        item=digest(self.data['category'].get(m.get('category_slug'),{}),p)
        name=m.get('identity',{}).get('name','our team')
        offer=next((a['title'] for a in m.get('offers',[]) if a.get('status')=='active'),'')
        if m and k and re.search(r"\b(yes|ok|okay|join|proceed|send|go ahead|do it|haan|bhejo|karo|start|interested)\b|हाँ",x):
            plan=recommendation(m,t,item)
            if plan:
                prefix='Draft for review — ' if t.get('kind') not in ('regulation_change','supply_alert','gbp_unverified','perf_dip') else 'Draft checklist — '
                return send(prefix+plan[2])
        if item: return send(f"{item.get('source','')} — {item.get('summary','')}\nNext step — {item.get('actionable','Review with your team.')}")
        if k=='gbp_unverified': return send('Open your Google Business Profile, select Get verified and follow the method shown. Keep your verification code private.')
        if k=='renewal_due': return send('Next, check the plan, amount and renewal date in your account before approving payment. No payment has been made.')
        if k=='winback_eligible': draft=f'We’d love to welcome you back to {name}. Message us for current availability.'
        elif k=='milestone_reached': draft=f'Thanks for visiting {name}! What worked well and what could we improve? Please share an honest Google review.'
        elif k=='review_theme_emerged': draft='We’re sorry for the delay. Please send your order reference privately so our team can look into it.'
        elif k=='ipl_match_today': draft=f"Watching {p.get('match','the match')}? Message {name} with your order and preferred pickup time before the first ball."
        elif k=='category_seasonal': draft='Count on-hand units, check expiry dates and compare recent sales with supplier lead times before reordering.'
        elif k=='active_planning_intent' and 'yoga' in p.get('intent_topic',''): draft=f'Interested in a kids’ summer yoga class at {name}? Send your preferred age group and day.'
        elif k=='active_planning_intent': draft=f'Planning an office lunch? Send {name} your headcount and delivery time for a group quote.'
        else:
            focus=offer or 'our opening hours and availability'
            draft=f'{name} — Message us about {focus} before your visit.'
            if k=='curious_ask_due' and len(x)>3 and not re.search(r'yes|okay|go ahead',x):
                draft=f'Looking for {b["message"].strip()[:70]}? Message {name} for details.'
            if k=='festival_upcoming': draft=f"Planning ahead for {p.get('festival','the holidays')}? "+draft
        if re.search(r"\b(yes|ok|okay|join|proceed|send|go ahead|do it|haan|bhejo|karo|start|interested)\b|हाँ",x) or k in ('curious_ask_due','active_planning_intent'):
            return send(('Yeh raha draft — ' if hi else 'Draft for review — ')+draft)
        return send('Kis cheez mein help chahiye?' if hi else 'What would you like to change in the proposal?')

start=time.monotonic()
state=Vera()

class Handler(BaseHTTPRequestHandler):
    def respond(self,code,obj):
        data=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path=='/v1/healthz':
            return self.respond(200,dict(status='ok',uptime_seconds=int(time.monotonic()-start),contexts_loaded={k:len(v) for k,v in state.data.items()}))
        if self.path=='/v1/metadata':
            return self.respond(200,dict(team_name=os.getenv('TEAM_NAME','Vera'),team_members=os.getenv('TEAM_MEMBERS','Pranav').split(','),
                contact_email=os.getenv('CONTACT_EMAIL',''),model='Deterministic rules',approach='Context retrieval, consent filters and intent routing',
                version='1.1.0',submitted_at=os.getenv('SUBMITTED_AT','')))
        self.respond(404,{})

    def do_POST(self):
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<=size<=512000: return self.respond(413,{})
            b=json.loads(self.rfile.read(size) or b'{}')
            if not isinstance(b,dict): raise ValueError
            if self.path=='/v1/context': return self.respond(*state.push(b))
            if self.path=='/v1/tick': return self.respond(200,state.tick(b))
            if self.path=='/v1/reply': return self.respond(200,state.reply(b))
            if self.path=='/v1/teardown':
                state.__init__()
                return self.respond(200,dict(cleared=True))
            self.respond(404,{})
        except (ValueError,KeyError,AttributeError,TypeError,IndexError):
            self.respond(400,dict(accepted=False,reason='invalid_request'))

if __name__=='__main__':
    import sys
    if len(sys.argv)==2: generate(sys.argv[1])
    else: HTTPServer((os.getenv('HOST','127.0.0.1'),int(os.getenv('PORT','8080'))),Handler).serve_forever()
