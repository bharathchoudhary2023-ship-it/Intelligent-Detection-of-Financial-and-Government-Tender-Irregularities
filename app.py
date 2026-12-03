"""SATARKA AI Streamlit command center. Run: streamlit run app.py"""
import json,os,uuid
from html import escape
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from storage import Store
from audit_engine import score_tenders,case_dossier
from data_generator import generate
from entity_graph import resolve_aliases,build_graph
from ingestion import extract_clauses,restrictive_clause_flags
from voice_agent import route_command,tag_feedback
from agents import AuditorAgent,BidderAgent

st.set_page_config(page_title='SATARKA AI | TenderGuard',layout='wide')
st.markdown('''<style>
.stApp { background:#07111e; color:#e5edf7; }
[data-testid="stSidebar"] { background:#0d1b2a; }
[data-testid="stHeader"] { background:rgba(7,17,30,.9); }
[data-testid="stMetric"] { background:#10243a; border:1px solid #25415e; padding:14px; border-radius:10px; }
div[data-testid="stTabs"] button { color:#a9c7e8; }
div[data-testid="stTabs"] button[aria-selected="true"] { color:#55d6be; border-bottom-color:#55d6be; }
</style>''',unsafe_allow_html=True)
st.title('SATARKA AI · TenderGuard')
st.caption('Evidence-first procurement intelligence · Risk indicators support human review')
if not Path('data/tenders.json').exists(): generate()
def load(name): return json.loads(Path('data',name+'.json').read_text(encoding='utf-8'))
store=Store()
tenders=load('tenders'); companies=load('companies'); bids=load('bids')
amendments_seed=load('amendments'); payments_seed=load('payments')
dataset_version=load('manifest')[0]['dataset_version']
for kind,rows in [('tender',tenders),('company',companies),('bid',bids),('amendment',amendments_seed),('payment',payments_seed)]:store.seed_if_version(kind,rows,dataset_version)
tenders=store.all('tender'); companies=store.all('company'); bids=store.all('bid')
amendments=store.all('amendment'); payments=store.all('payment')
if not store.all('citizen_report'): store.save_many('citizen_report',load('citizen_reports'))
reports=store.all('citizen_report')
@st.cache_data(show_spinner=False)
def cached_assessment(tenders,bids,companies,reports,amendments,payments):
    return score_tenders(tenders,bids,companies,reports,amendments,payments)
cases=cached_assessment(tenders,bids,companies,reports,amendments,payments)
def render_vendor_graph():
    graph=build_graph(companies,bids,tenders)
    try:
        from pyvis.network import Network
        net=Network(height='560px',width='100%',directed=False); net.from_nx(graph); graph_path=Path('data/vendor_graph.html'); net.save_graph(str(graph_path)); components.html(graph_path.read_text(encoding='utf-8'),height=580,scrolling=True)
    except ImportError: st.json({'nodes':list(graph.nodes(data=True)),'edges':[{'from':u,'to':v,**d} for u,v,d in graph.edges(data=True)]})
def render_table(rows):
    if not rows: st.caption('No records.'); return
    columns=list(rows[0]); cells=lambda row:''.join(f'<td>{escape(str(row.get(col,"")))}</td>' for col in columns)
    markup='<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse"><thead><tr>'+''.join(f'<th style="text-align:left;padding:8px;border-bottom:1px solid #777">{escape(str(col))}</th>' for col in columns)+'</tr></thead><tbody>'+''.join('<tr>'+cells(row)+'</tr>' for row in rows)+'</tbody></table></div>'
    st.markdown(markup,unsafe_allow_html=True)
with st.sidebar:
    st.header('Source file ingestion')
    source=st.file_uploader('CSV, JSON, Excel, or PDF',type=['csv','json','xlsx','xls','pdf'])
    source_kind=st.selectbox('Record type',['tender','bid','company','amendment','payment','citizen_report'])
    if source and st.button('Ingest source file'):
        import tempfile
        from ingestion import ingest_file
        with tempfile.NamedTemporaryFile(suffix=Path(source.name).suffix,delete=False) as f:f.write(source.getvalue()); source_path=f.name
        try:
            result=ingest_file(source_path,source_kind,store); st.json(result)
            if result.get('kind')!='document': st.rerun()
        except (ValueError,RuntimeError) as exc: st.error(str(exc))
tabs=st.tabs(['Auditor','Bidder','Citizen Social Audit','Simulator'])
with tabs[0]:
    st.subheader('Triage queue')
    render_table([{'Tender':c['tender_id'],'Vendor':c['awarded_vendor'],'Risk':c['risk_score'],'Band':c['risk_band']} for c in cases])
    try:
        import plotly.graph_objects as go
        tender_by_id={t['tender_id']:t for t in tenders}; departments=sorted({t.get('department','Unknown') for t in tenders}); years=sorted({t.get('financial_year','Unknown') for t in tenders})
        z=[[None for _ in years] for _ in departments]
        for i,department in enumerate(departments):
            for j,year in enumerate(years):
                scores=[c['risk_score'] for c in cases if tender_by_id[c['tender_id']].get('department','Unknown')==department and tender_by_id[c['tender_id']].get('financial_year','Unknown')==year]
                if scores:z[i][j]=sum(scores)/len(scores)
        fig=go.Figure(data=go.Heatmap(z=z,x=years,y=departments,colorscale='YlOrRd',colorbar={'title':'Mean risk'},text=[[f'{v:.0f}' if v is not None else '' for v in row] for row in z],texttemplate='%{text}'))
        fig.update_layout(margin={'l':10,'r':10,'t':10,'b':10},height=250); st.plotly_chart(fig,width='stretch')
    except (ImportError,ValueError): pass
    chosen=st.selectbox('Open evidence dossier',[c['tender_id'] for c in cases])
    dossier=case_dossier(chosen,tenders,cases); st.json(dossier)
    assessment=dossier['assessment']
    st.subheader(f"Evidence review · {assessment['risk_score']}/100 · {assessment['risk_band']}")
    for item in assessment['evidence']:
        with st.container(border=True):
            st.markdown(f"**{item['signal']}**  \n{item['detail']}")
            proof,checks=st.columns(2)
            with proof:
                st.markdown('**Source records**')
                for ref in item['source_refs']:st.caption(f"{ref.get('file','source')} · {ref.get('location','record')}")
            with checks:
                st.markdown('**Benign checks to review**')
                for check in item['benign_checks']:st.markdown(f'- {check}')
    st.download_button('Export Case Dossier JSON',json.dumps(dossier,indent=2,ensure_ascii=False),file_name=f'{chosen}-dossier.json',mime='application/json')
    with st.expander('Source ingestion audit log'):
        render_table(store.log())
    if st.button('Show vendor relationship graph'):
        render_vendor_graph()
    st.subheader('Auditor copilot')
    q=st.text_input('Type a command',key='auditor_q')
    if q:
        result=route_command(q,'auditor',AuditorAgent(tenders,cases,companies,bids)); st.json(result)
        if result.get('action')=='open_vendor_graph':render_vendor_graph()
    recording=st.audio_input('Or record an auditor command')
    if recording:
        try:
            from voice_agent import transcribe_audio,speak
            command=transcribe_audio(recording.getvalue()); result=route_command(command,'auditor',AuditorAgent(tenders,cases,companies,bids),model=os.getenv('ANTHROPIC_VOICE_MODEL','claude-haiku-4-5'))
            st.write('Heard:',command); st.json(result)
            if result.get('action')=='open_vendor_graph':render_vendor_graph()
            speech=speak(result.get('answer','Done.'),'data/voice_response.mp3'); st.audio(speech)
        except RuntimeError as exc: st.info(str(exc))
with tabs[1]:
    st.subheader('Bidder checklist copilot')
    tender=st.selectbox('Tender',tenders,key='bidder_tender',format_func=lambda t:f"{t['tender_id']} · {t['title']}")
    upload=st.file_uploader('Upload tender PDF',type=['pdf'])
    text=st.text_area('Or paste tender clauses')
    clause_sources=[]
    if upload:
        from ingestion import extract_pdf
        import tempfile,os
        with tempfile.NamedTemporaryFile(suffix='.pdf',delete=False) as f:f.write(upload.getvalue()); pdf_path=f.name
        try:
            pages=extract_pdf(pdf_path); text='\n'.join(p['text'] for p in pages)
            clause_sources=[{'clause':clause,'source_ref':page['source_ref']} for page in pages for clause in page['clauses']]
            st.json([p['extracted_fields'] for p in pages if p['extracted_fields']])
        finally:os.unlink(pdf_path)
    if text:
        clauses=extract_clauses(text); tender['clauses']=clauses; st.write('Extracted clauses')
        if not clause_sources:clause_sources=[{'clause':clause,'source_ref':{'file':'pasted_text','location':f'clause {i+1}'}} for i,clause in enumerate(clauses)]
        st.json(clause_sources)
        flags=restrictive_clause_flags(clauses)
        if flags:
            details=[]
            for item in flags:
                source=next((entry['source_ref'] for entry in clause_sources if entry['clause']==item['clause']),{})
                details.append(f"{item['reason']} {item['clause']} (source: {source})")
            st.warning('\n'.join(details))
        else: st.success('No configured restrictive wording patterns were detected.')
    query=st.text_input('Ask about eligibility or checklist',key='bidder_q')
    if query: st.json(BidderAgent(tenders).handle(query+' '+tender['tender_id'],text,source_refs=[item['source_ref'] for item in clause_sources]))
    recording=st.audio_input('Or record a bidder question')
    if recording:
        try:
            from voice_agent import transcribe_audio
            from voice_agent import speak
            command=transcribe_audio(recording.getvalue()); st.write('Heard:',command); answer=BidderAgent(tenders).handle(command+' '+tender['tender_id'],text,source_refs=[item['source_ref'] for item in clause_sources],model=os.getenv('ANTHROPIC_VOICE_MODEL','claude-haiku-4-5')); st.json(answer); st.audio(speak(answer.get('model_answer') or answer['answer'],'data/bidder_voice_response.mp3'))
        except RuntimeError as exc: st.info(str(exc))
with tabs[2]:
    st.subheader('Jan-Satarka citizen ground-truth report')
    citizen_audio=st.audio_input('Optional voice feedback (Hindi, Bengali, Tamil, Telugu, Kannada, or English)')
    transcript=''
    if citizen_audio:
        try:
            from voice_agent import transcribe_audio
            transcript=transcribe_audio(citizen_audio.getvalue())
        except RuntimeError as exc:st.info(str(exc))
    with st.form('citizen_report'):
        tid=st.selectbox('Project / tender',[t['tender_id'] for t in tenders]); message=st.text_area('Describe what you observed',value=transcript); location=st.text_input('Location (optional)'); photo=st.file_uploader('Optional site photo',type=['jpg','jpeg','png']); submitted=st.form_submit_button('Submit report')
    if submitted and message.strip():
        import hashlib
        if 'citizen_session_token' not in st.session_state:st.session_state.citizen_session_token=str(uuid.uuid4())
        reporter_hash=hashlib.sha256(st.session_state.citizen_session_token.encode()).hexdigest()
        report_id=str(uuid.uuid4()); attachments=[]
        if photo:
            photo_dir=Path('data/citizen_uploads'); photo_dir.mkdir(parents=True,exist_ok=True); suffix=Path(photo.name).suffix.lower(); photo_path=photo_dir/f'{report_id}{suffix}'; photo_path.write_bytes(photo.getvalue()); attachments.append(str(photo_path))
        tags=tag_feedback(message); report={'report_id':report_id,'tender_id':tid,'text':message,'issue_tag':tags['issue_tag'],'language':tags['language'],'location':location,'reporter_hash':reporter_hash,'attachments':attachments,'source_ref':{'file':'citizen_portal','location':'submission','kind':'ground'}}
        store.save('citizen_report',report); reports=store.all('citizen_report'); Path('data/citizen_reports.json').write_text(json.dumps(reports,indent=2),encoding='utf-8'); st.success('Report recorded. Reports are reviewed as a cluster and do not establish wrongdoing.'); st.json(tags); st.rerun()
    st.json([{key:value for key,value in report.items() if key!='reporter_hash'} for report in reports])
with tabs[3]:
    st.subheader('Live scenario simulator')
    scenario=st.selectbox('Scenario',['Inject shared-director ring','Inject citizen report cluster','Legitimate high-cost specialty tender'])
    if st.button('Apply scenario'):
        if scenario.startswith('Inject shared'):
            demo=[{'name':'Demo Ring Vendor A','directors':['DIN-094812','DIN-DEMO'],'addresses':['#44 Main Road','#99 Audit Street'],'source_ref':{'file':'simulator','location':'company A'}},{'name':'Demo Ring Vendor B','directors':['DIN-094812','DIN-DEMO'],'addresses':['#44 Main Road','#99 Audit Street'],'source_ref':{'file':'simulator','location':'company B'}}]
            for c in demo:store.save('company',c)
            for vendor,amount in [('Demo Ring Vendor A',21630000),('Demo Ring Vendor B',24000000)]:store.save('bid',{'tender_id':'PWD-2025-0842','vendor':vendor,'amount':amount,'bid_text':'Supply and lay bituminous concrete including preparation, compaction, and quality testing.','source_ref':{'file':'simulator','location':vendor}})
            st.success('Two connected bidders were added to the tender.'); st.rerun()
        elif scenario.startswith('Inject citizen'):
            for i in range(3):store.save('citizen_report',{'report_id':str(uuid.uuid4()),'tender_id':tenders[0]['tender_id'],'text':f'Work is incomplete at distinct site segment {i+1}','issue_tag':'quality','reporter_hash':str(uuid.uuid4()),'location':f'segment {i+1}','source_ref':{'file':'simulator','location':f'report {i+1}','kind':'ground'}})
            reports=store.all('citizen_report')
            Path('data/citizen_reports.json').write_text(json.dumps(reports,indent=2),encoding='utf-8'); st.success('Three independent reports added.'); st.rerun()
        else:
            demo={'tender_id':'SIM-LEGIT-HIGH-COST','department':'Public Works','category':'Specialty Bridge','financial_year':'2025-26','title':'Specialty flood-resistant bridge with deep foundations','estimated_cost':89000000,'awarded_vendor':'Demo Specialty Engineering','award_amount':87000000,'bid_count':3,'bid_window_days':30,'amendment_amount':0,'payment_amount':87000000,'source_ref':{'file':'simulator','location':'legitimate specialty scenario'}}
            store.save('tender',demo); store.save('company',{'name':'Demo Specialty Engineering','directors':['DIN-SPECIAL'],'addresses':['Specialist Industrial Park'],'source_ref':{'file':'simulator','location':'company'}})
            for vendor,amount in [('Demo Specialty Engineering',87000000),('Bridge Design Partners',89500000),('Civic Structure Group',92000000)]:store.save('bid',{'tender_id':demo['tender_id'],'vendor':vendor,'amount':amount,'source_ref':{'file':'simulator','location':vendor}})
            st.success('A high-cost specialty tender was added with a separate peer group.'); st.rerun()
    st.json(score_tenders(tenders,bids,companies,reports,store.all('amendment'),store.all('payment')))
