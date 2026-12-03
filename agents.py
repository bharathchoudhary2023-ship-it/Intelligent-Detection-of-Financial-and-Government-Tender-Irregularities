"""Role-separated deterministic assistants; optional Claude adapter is opt-in."""
import json,os,re
from audit_engine import case_dossier

def _claude_tool_turn(query,system,tools,dispatch,valid_ids,model=None):
    """Ask Claude to select deterministic tools; never accept model-invented IDs."""
    if not os.getenv('ANTHROPIC_API_KEY'): return None
    try:
        import anthropic
        client=anthropic.Anthropic(api_key=os.environ['ANTHROPIC_API_KEY'])
        messages=[{'role':'user','content':query}]
        model=model or os.getenv('ANTHROPIC_MODEL','claude-sonnet-4-5')
        used_tools=[]
        for _ in range(4):
            response=client.messages.create(model=model,max_tokens=900,system=system,messages=messages,tools=tools)
            calls=[block for block in response.content if getattr(block,'type',None)=='tool_use']
            if not calls:
                answer=' '.join(block.text for block in response.content if getattr(block,'type',None)=='text').strip()
                mentioned=set(re.findall(r'\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b',answer))
                if mentioned-valid_ids: return {'answer':'I could not verify all tender IDs in that response. Review the deterministic tool results below.','model_answer_rejected':True}
                return {'answer':answer,'tool_results':used_tools}
            messages.append({'role':'assistant','content':response.content})
            results=[]
            for call in calls:
                try: result=dispatch(call.name,call.input)
                except Exception as exc: result={'error':str(exc)}
                used_tools.append({'tool':call.name,'result':result})
                results.append({'type':'tool_result','tool_use_id':call.id,'content':json.dumps(result,ensure_ascii=False,default=str)})
            messages.append({'role':'user','content':results})
        return {'answer':'Tool limit reached. Review the deterministic results.','model_answer_rejected':True,'tool_results':used_tools}
    except Exception:
        return None

class AuditorAgent:
    def __init__(self,tenders,cases,companies=(),bids=()): self.tenders=tenders; self.cases=cases; self.companies=companies; self.bids=bids
    def _tools(self):
        tools=[{'name':'rank_tenders','description':'Get risk-ranked tenders from the deterministic audit engine.','input_schema':{'type':'object','properties':{'band':{'type':'string','enum':['all','Low','Medium','High','Critical']}},'required':['band']}},{'name':'open_dossier','description':'Open an evidence dossier for an exact known tender ID.','input_schema':{'type':'object','properties':{'tender_id':{'type':'string'}},'required':['tender_id']}},{'name':'vendor_network','description':'Find exact registry links and co-bids for a known vendor.','input_schema':{'type':'object','properties':{'vendor':{'type':'string'}},'required':['vendor']}}]
        def dispatch(name,args):
            if name=='rank_tenders':
                rows=self.cases if args['band']=='all' else [c for c in self.cases if c.get('risk_band')==args['band']]
                return sorted(rows,key=lambda c:c['risk_score'],reverse=True)
            if name=='open_dossier': return case_dossier(args['tender_id'],self.tenders,self.cases)
            if name=='vendor_network':
                vendor=args['vendor']; company=next((c for c in self.companies if c.get('name')==vendor),None)
                if company is None:return {'error':'Unknown exact vendor name'}
                links=[]
                for other in self.companies:
                    if other is company:continue
                    for key in ('directors','addresses','phones'):
                        shared=sorted(set(map(str,company.get(key,[]) or []))&set(map(str,other.get(key,[]) or [])))
                        if shared:links.append({'vendor':other['name'],'relationship':key,'shared_values':shared,'source_refs':[company.get('source_ref'),other.get('source_ref')]})
                co_bids=[b for b in self.bids if b.get('vendor')==vendor]
                co_bid_links=[]
                tender_ids={b.get('tender_id') for b in co_bids}
                for row in self.bids:
                    if row.get('tender_id') in tender_ids and row.get('vendor')!=vendor:
                        co_bid_links.append({'vendor':row.get('vendor'),'tender_id':row.get('tender_id'),'source_ref':row.get('source_ref')})
                return {'vendor':vendor,'links':links,'co_bid_tenders':[b.get('tender_id') for b in co_bids],'co_bid_partners':co_bid_links}
            return {'error':'Unsupported tool'}
        return tools,dispatch
    def handle(self,query,model=None):
        if os.getenv('ANTHROPIC_API_KEY'):
            tools,dispatch=self._tools(); llm=_claude_tool_turn(query,'You are the SATARKA auditor. Use only tools for tender facts. Explain risk as an investigation lead, cite only references returned by tools, and list benign checks. Never allege fraud.',tools,dispatch,{t['tender_id'] for t in self.tenders},model)
            if llm:
                used=[item.get('tool') for item in llm.get('tool_results',[])]
                action='open_vendor_graph' if 'vendor_network' in used else ('open_dossier' if 'open_dossier' in used else ('rank_tenders' if 'rank_tenders' in used else 'auditor_investigation'))
                return {'action':action,'answer':llm['answer'],'tool_results':llm.get('tool_results',[]),'model_answer_rejected':llm.get('model_answer_rejected',False)}
        q=query.lower()
        if any(w in q for w in ('critical','highest','rank','risk')):
            ranked=self.cases
            if 'critical' in q: ranked=[c for c in ranked if c.get('risk_band')=='Critical']
            elif 'high' in q: ranked=[c for c in ranked if c.get('risk_band') in ('High','Critical')]
            ranked=sorted(ranked,key=lambda c:c.get('risk_score',0),reverse=True)
            summary='; '.join(f"{c['tender_id']} {c['risk_score']} percent, {c['risk_band']}" for c in ranked[:3]) or 'No tenders match that risk band.'
            return {'action':'rank_tenders','results':ranked,'answer':f"{len(ranked)} tender(s). {summary}"}
        ids=[t['tender_id'] for t in self.tenders if t['tender_id'].lower() in q]
        if ids:
            try:
                dossier=case_dossier(ids[0],self.tenders,self.cases); assessment=dossier['assessment']
                signals=', '.join(e['signal'] for e in assessment['evidence']) or 'no scored signals'
                return {'action':'open_dossier','dossier':dossier,'answer':f"{ids[0]} has a risk score of {assessment['risk_score']} percent, {assessment['risk_band']}. Signals: {signals}. Verify the listed benign checks."}
            except KeyError: pass
        if any(w in q for w in ('network','graph','relationship','connections')):
            vendor=next((c.get('name') for c in self.companies if c.get('name','').lower() in q),None)
            if vendor is None:vendor=next((t.get('awarded_vendor') for t in self.tenders if t.get('awarded_vendor','').lower() in q),None)
            return {'action':'open_vendor_graph','vendor':vendor,'answer':f'Open the relationship graph{f" centered on {vendor}" if vendor else ""}.'}
        return {'action':'help','answer':'Ask me to rank high-risk tenders or name a tender ID to open its evidence dossier.'}

class BidderAgent:
    def __init__(self,tenders): self.tenders=tenders
    def handle(self,query,document_text='',_allow_model=True,source_refs=None,model=None):
        text=(query+' '+document_text).lower(); tender=next((t for t in self.tenders if t['tender_id'].lower() in text),None)
        keywords=['turnover','experience','gst','pan','emd','digital signature','eligibility']
        found=[k for k in keywords if k in text]
        clauses=tender.get('clauses',[]) if tender else []
        result={'action':'validate_checklist','tender_id':tender['tender_id'] if tender else None,'detected_requirements':found,'tender_clauses':clauses,'source_refs':source_refs or ([tender.get('source_ref')] if tender else []),'missing_requirements':[c for c in clauses if not any(k in c.lower() for k in found)],'answer':'Checklist extracted from supplied text. Confirm every requirement against the official tender document.' if document_text else 'Provide tender text or a tender ID and requirements to check.'}
        if _allow_model and os.getenv('ANTHROPIC_API_KEY'):
            ids={t['tender_id'] for t in self.tenders}
            tool={'name':'validate_checklist','description':'Validate supplied bidder document text against the exact tender record and extract requirement keywords.','input_schema':{'type':'object','properties':{'tender_id':{'type':'string'},'document_text':{'type':'string'}},'required':['tender_id','document_text']}}
            def dispatch(name,args):
                if name!='validate_checklist' or args['tender_id'] not in ids:return {'error':'Unknown tender ID; use an exact ID from the uploaded record.'}
                return self.handle(args['tender_id'],args['document_text'],_allow_model=False,source_refs=source_refs)
            llm=_claude_tool_turn(query+'\nDOCUMENT TEXT:\n'+document_text,'You are the SATARKA bidder checklist assistant. Use the validation tool before stating tender requirements. Do not invent tender rules or guarantee eligibility.',[tool],dispatch,ids,model)
            if llm:
                result['model_answer']=llm['answer']; result['model_answer_rejected']=llm.get('model_answer_rejected',False); result['tool_results']=llm.get('tool_results',[])
        return result

def optional_claude_reply(prompt,system):
    key=os.getenv('ANTHROPIC_API_KEY')
    if not key:return None
    try:
        import anthropic
        client=anthropic.Anthropic(api_key=key)
        msg=client.messages.create(model=os.getenv('ANTHROPIC_MODEL','claude-3-5-sonnet-latest'),max_tokens=500,system=system,messages=[{'role':'user','content':prompt}])
        return ''.join(block.text for block in msg.content if getattr(block,'type',None)=='text')
    except Exception as exc:return {'error':str(exc)}
