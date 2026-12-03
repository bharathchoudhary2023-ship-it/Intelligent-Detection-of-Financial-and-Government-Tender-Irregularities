"""Contextual risk scoring. Scores prioritize human review and never assert fraud."""
from collections import defaultdict
from statistics import median, pstdev
from schemas import Evidence
from entity_graph import bid_text_similarity

BANDS=[(30,'Low'),(60,'Medium'),(80,'High'),(100,'Critical')]
def _ref(obj):
    r=obj.get('source_ref',{}) if isinstance(obj,dict) else {}
    return r if isinstance(r,dict) else {'file':r.file,'location':r.location,'kind':r.kind}
def _band(score): return next((label for top,label in BANDS if score<=top),'Critical')
def score_tenders(tenders,bids=(),companies=(),reports=(),amendments=(),payments=()):
    peers=defaultdict(list); bidmap=defaultdict(list); amendment_map=defaultdict(list); payment_map=defaultdict(list); comp={c.get('name'):c for c in companies}
    for t in tenders: peers[(t.get('department'),t.get('category'),t.get('financial_year'))].append(float(t.get('award_amount') or 0))
    for b in bids: bidmap[b.get('tender_id')].append(b)
    for row in amendments:amendment_map[row.get('tender_id')].append(row)
    for row in payments:payment_map[row.get('tender_id')].append(row)
    rotation={}
    for tid,rows in bidmap.items():
        vendors=sorted(set(b.get('vendor') for b in rows))
        for i,a in enumerate(vendors):
            for b in vendors[i+1:]:
                rec=rotation.setdefault((a,b),{'tenders':set(),'winners':set()}); rec['tenders'].add(tid)
                winner=next((t.get('awarded_vendor') for t in tenders if t.get('tender_id')==tid),None)
                if winner in (a,b): rec['winners'].add(winner)
    reportmap=defaultdict(list)
    for r in reports: reportmap[r.get('tender_id')].append(r)
    text_matchmap=defaultdict(list)
    for match in bid_text_similarity(bids):text_matchmap[match['tender_id']].append(match)
    output=[]
    for t in tenders:
        tid=t.get('tender_id'); amount=float(t.get('award_amount') or 0); group=peers[(t.get('department'),t.get('category'),t.get('financial_year'))]; med=median(group) if group else amount
        evidence=[]
        amend_rows=amendment_map[tid]; payment_rows=payment_map[tid]
        amend=sum(float(row.get('amount') or 0) for row in amend_rows) if amend_rows else float(t.get('amendment_amount') or 0)
        payment=sum(float(row.get('amount') or 0) for row in payment_rows) if payment_rows else float(t.get('payment_amount') or 0)
        money_refs=[_ref(row) for row in [*amend_rows,*payment_rows]] or [_ref(t)]
        if amend and amount and amend/amount>=.2:
            evidence.append(Evidence('Post-award amendment spike',f'Amendments are {amend/amount:.0%} of award value.',[_ref(t),*[_ref(row) for row in amend_rows]],['Check approved scope changes, escalation clauses, and commodity indices.'],min(30,amend/amount*35)))
        if amount and payment/amount>=1.2:
            evidence.append(Evidence('Payment exceeds original award',f'Recorded payments total {payment/amount:.0%} of the original award value.',[_ref(t),*[_ref(row) for row in payment_rows]],['Reconcile certified amendments, milestone approvals, retention, taxes, and payment ledger entries.'],min(18,(payment/amount-1)*25)))
        if len(group)>=3 and med and amount>med*1.3:
            evidence.append(Evidence('Peer price deviation',f'Award is {(amount/med-1):.0%} above peer median ({med:,.0f}) for department, category, and financial year.',[_ref(t)],['Check scope, location, quality specifications, and market price movements.'],min(20,(amount/med-1)*30)))
        if len(group)>=3:
            deviation=pstdev(group); mean=sum(group)/len(group)
            z_score=(amount-mean)/deviation if deviation else 0
            if z_score>=2.5:
                evidence.append(Evidence('Peer-normalized price outlier',f'Award is {z_score:.2f} standard deviations above its department/category/financial-year peer mean.',[_ref(t)],['Check comparable scope, local market costs, material indices, and data quality.'],min(18,round((z_score-2)*5))))
        bs=bidmap[tid]; count=int(t.get('bid_count') or len(bs))
        if count<=1:evidence.append(Evidence('Single-bid tender',f'{count} valid bid(s) recorded.',[_ref(t)],['Check publication reach, deadline, and eligibility requirements.'],12))
        if int(t.get('bid_window_days') or 99)<7:evidence.append(Evidence('Short bid window',f"Only {t.get('bid_window_days')} days were available.",[_ref(t)],['Check urgency justification and applicable minimum notice period.'],10))
        if count>=2 and bs:
            vals=sorted(float(b.get('amount') or 0) for b in bs); spread=(vals[-1]-vals[0])/vals[0] if vals[0] else 0
            if spread>=.35:evidence.append(Evidence('Wide bid spread',f'Highest bid is {spread:.0%} above lowest bid.',[_ref(b) for b in bs],['Compare technical scope and independently priced cost components.'],min(15,spread*15)))
            if len(vals)>=3 and vals[1]>0:
                runner_gap=(vals[1]-vals[0])/vals[0]; upper_gap=(vals[-1]-vals[1])/vals[1]
                if runner_gap<=.05 and upper_gap>=.25:
                    evidence.append(Evidence('Possible cover-bid pattern',f'Winning bids are {runner_gap:.1%} apart, while the next bid is {upper_gap:.1%} above the runner-up.',[_ref(b) for b in bs],['Check bid independence, itemized pricing, and technical compliance. Similar pricing alone does not establish coordination.'],12))
        for match in text_matchmap[tid]:
            evidence.append(Evidence('Similar bid text',f"{match['vendor_a']} and {match['vendor_b']} bid text cosine similarity is {match['similarity']:.2f}.",[_ref(b) for b in bs if b.get('vendor') in (match['vendor_a'],match['vendor_b'])],['Review common templates, required wording, and independent authorship.'],8))
        winners=set(t.get('awarded_vendor') for t in tenders if t.get('tender_id')==tid)
        for (a,b),pattern in rotation.items():
            if len(pattern['tenders'])>=3 and len(pattern['winners'])==2 and tid in pattern['tenders'] and winners.intersection((a,b)):
                evidence.append(Evidence('Recurring co-bidding and rotating wins',f'{a} and {b} co-bid on {len(pattern["tenders"])} tenders and each won at least one.',[_ref(row) for row in bids if row.get('tender_id') in pattern['tenders'] and row.get('vendor') in (a,b)],['Check market concentration, tender eligibility, and independent bid preparation. Repeated participation alone is not proof of coordination.'],12)); break
        # Common procurement ceilings can cause bid splitting; these are review points, not universal legal limits.
        for ceiling in (500000,1000000,2500000,5000000,10000000,25000000,50000000):
            if 0 < amount < ceiling and amount >= ceiling*.97:
                near=[p for p in tenders if p is not t and p.get('department')==t.get('department') and p.get('category')==t.get('category') and abs(float(p.get('award_amount') or 0)-amount)<ceiling*.03]
                if near:
                    evidence.append(Evidence('Possible threshold clustering',f'Award is near illustrative {ceiling:,.0f} review ceiling; {len(near)} similar awards exist in the same department/category.',[_ref(t),*[_ref(p) for p in near]],['Check the applicable jurisdictional threshold, project lots, and documented procurement strategy.'],8)); break
        vendor=t.get('awarded_vendor'); company=comp.get(vendor,{})
        shared=[]
        for othername,other in comp.items():
            if othername==vendor:continue
            for key in ('directors','addresses','phones'):
                overlap=set(map(str,company.get(key,[]) or []))&set(map(str,other.get(key,[]) or []))
                if overlap:shared.append((othername,key,sorted(overlap)))
        if shared:evidence.append(Evidence('Linked bidder attributes','; '.join(f'{vendor} and {n} share {k}: {", ".join(v)}' for n,k,v in shared),[_ref(company),*[_ref(comp[n]) for n,_,_ in shared]],['Verify declared ownership, common service providers, and registry records.'],22))
        ground=[r for r in reportmap[tid] if r.get('issue_tag') in ('work_not_done','quality','overbilling','delay')]
        # Reports only corroborate when at least three independent people describe the same issue.
        issue_groups=defaultdict(list)
        for report in ground: issue_groups[report.get('issue_tag')].append(report)
        cluster=[]; cluster_count=0
        for issue,issue_reports in issue_groups.items():
            distinct={r.get('reporter_hash') for r in issue_reports if r.get('reporter_hash')}
            fingerprints={(' '.join(str(r.get('text','')).lower().split()),str(r.get('location','')).lower()) for r in issue_reports}
            count=min(len(distinct),len(fingerprints))
            if count>cluster_count: cluster_count=count; cluster=issue_reports
        if cluster_count>=3 and (amend or payment>amount):
            evidence.append(Evidence('Citizen ground-truth cluster',f'{cluster_count} distinct reports describe {cluster[0].get("issue_tag")} alongside a financial/document signal.',[_ref(t),*money_refs,*[_ref(r) for r in cluster]],['Independently verify the site, completion certificate, and payment milestone.'],25))
        clauses=t.get('clauses',[]) or []
        restrictive=[c for c in clauses if any(term in str(c).lower() for term in ('specific brand','only approved','single manufacturer','must be located','at least 10 years'))]
        if restrictive:evidence.append(Evidence('Potentially restrictive eligibility',f'{len(restrictive)} clause(s) may narrow competition: {"; ".join(map(str,restrictive))}',[_ref(t)],['Review the official procurement rules and technical justification for each condition.'],10))
        score=min(100,round(sum(e.points for e in evidence)))
        output.append({'tender_id':tid,'risk_score':score,'risk_band':_band(score),'awarded_vendor':vendor,'peer_median':round(med,2),'peer_count':len(group),'evidence':[e.to_dict() for e in evidence],'paper_money_ground':bool(cluster_count>=3 and (amend or payment>amount))})
    # Optional unsupervised peer anomaly signal is enabled only with enough comparable records.
    try:
        from sklearn.ensemble import IsolationForest
        lookup={c['tender_id']:c for c in output}
        for key,group in peers.items():
            rows=[t for t in tenders if (t.get('department'),t.get('category'),t.get('financial_year'))==key]
            if len(rows)<10: continue
            matrix=[[float(t.get('award_amount') or 0),float(t.get('estimated_cost') or 0),float(t.get('amendment_amount') or 0),float(t.get('bid_count') or 0)] for t in rows]
            labels=IsolationForest(contamination='auto',random_state=11).fit_predict(matrix)
            for tender,label in zip(rows,labels):
                if label<0:
                    lookup[tender['tender_id']]['evidence'].append(Evidence('Peer feature outlier','A multivariate outlier model marked this record unusual within its department/category/financial-year peer group.',[_ref(tender)],['Review the source data and scope context; this model does not identify misconduct.'],8).to_dict())
                    lookup[tender['tender_id']]['risk_score']=min(100,lookup[tender['tender_id']]['risk_score']+8)
                    lookup[tender['tender_id']]['risk_band']=_band(lookup[tender['tender_id']]['risk_score'])
    except (ImportError,ValueError): pass
    return sorted(output,key=lambda x:x['risk_score'],reverse=True)

def case_dossier(tender_id,tenders,cases):
    t=next((t for t in tenders if t.get('tender_id')==tender_id),None); c=next((c for c in cases if c['tender_id']==tender_id),None)
    if not t or not c: raise KeyError(f'Unknown tender: {tender_id}')
    return {'title':'SATARKA AI Audit Evidence Dossier','notice':'Risk indicators support human review; they are not findings of fraud.','tender':t,'assessment':c}
