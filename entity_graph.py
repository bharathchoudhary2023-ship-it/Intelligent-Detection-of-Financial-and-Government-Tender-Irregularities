"""Vendor alias resolution and explainable relationship graph."""
import re, itertools
from collections import defaultdict
try:
    import networkx as nx
except ImportError: nx=None

SUFFIXES={'private','limited','pvt','ltd','llp','inc','company','co'}
EXPANSIONS={'infra':'infrastructure','infr':'infrastructure','const':'construction','constr':'construction','engg':'engineering','corp':'corporation','intl':'international'}
def normalize_name(name):
    words=re.findall(r'[a-z0-9]+',str(name).lower())
    return ' '.join(EXPANSIONS.get(w,w) for w in words if w not in SUFFIXES)
def similarity(a,b):
    try:
        from rapidfuzz.fuzz import ratio
        return ratio(normalize_name(a),normalize_name(b))/100
    except ImportError:
        from difflib import SequenceMatcher
        return SequenceMatcher(None,normalize_name(a),normalize_name(b)).ratio()
def resolve_aliases(names,threshold=.86):
    canonical={}; scores=[]
    for name in sorted(set(names),key=lambda x:(normalize_name(x),x)):
        match=max(((similarity(name,c),c) for c in canonical),default=(0,None))
        if match[0]>=threshold: canonical[name]=canonical[match[1]]; scores.append({'name':name,'canonical':canonical[name],'similarity':round(match[0],3)})
        else: canonical[name]=name; scores.append({'name':name,'canonical':name,'similarity':1.0})
    return canonical,scores

def build_graph(companies,bids=(),tenders=()):
    if nx is None: raise RuntimeError('Install networkx to build relationship graphs')
    g=nx.Graph(); by_name={}; aliases,_=resolve_aliases([c.get('name','') for c in companies])
    for c in companies:
        name=c.get('name'); by_name[name]=c; canonical=aliases.get(name,name)
        g.add_node(canonical,kind='vendor',aliases=[])
        if name!=canonical:
            g.nodes[canonical]['aliases'].append(name)
            g.add_edge(name,canonical,relationship='alias',similarity=similarity(name,canonical),source_ref=c.get('source_ref'))
            g.add_node(name,kind='vendor_alias',source_ref=c.get('source_ref'))
        for key,kind in [('directors','director'),('addresses','address'),('phones','phone')]:
            for value in c.get(key,[]) or []:
                value=str(value).strip(); node=f'{kind}:{value}'; g.add_node(node,kind=kind)
                g.add_edge(name,node,relationship=f'shared_{kind}',source_ref=c.get('source_ref'))
    tender_vendors={}
    for b in bids:
        tender_vendors.setdefault(b.get('tender_id'),set()).add(b.get('vendor'))
        tender_node=f"tender:{b.get('tender_id')}"; vendor=b.get('vendor')
        if vendor:g.add_node(vendor,kind=g.nodes[vendor].get('kind','vendor') if vendor in g else 'vendor')
        g.add_node(tender_node,kind='tender',tender_id=b.get('tender_id'))
        if vendor:g.add_edge(vendor,tender_node,relationship='bid_in',source_ref=b.get('source_ref'))
    for tid,vendors in tender_vendors.items():
        for a,b in itertools.combinations(sorted(vendors),2):
            if a in g and b in g:
                if g.has_edge(a,b):
                    g[a][b]['co_bid_count']=g[a][b].get('co_bid_count',0)+1
                    g[a][b].setdefault('tender_ids',[]).append(tid)
                else: g.add_edge(a,b,relationship='co_bid',co_bid_count=1,tender_ids=[tid])
    for tender in tenders:
        tid=tender.get('tender_id'); vendor=tender.get('awarded_vendor'); node=f'tender:{tid}'
        g.add_node(node,kind='tender',tender_id=tid)
        if vendor:
            g.add_node(vendor,kind=g.nodes[vendor].get('kind','vendor') if vendor in g else 'vendor')
            g.add_edge(vendor,node,relationship='awarded',source_ref=tender.get('source_ref'))
    # Link related tenders that cluster just below common review ceilings.
    for ceiling in (500000,1000000,2500000,5000000,10000000,25000000,50000000):
        candidates=[t for t in tenders if ceiling*.97<=float(t.get('award_amount') or 0)<ceiling]
        for t in candidates:
            related=[p for p in candidates if p.get('department')==t.get('department') and p.get('category')==t.get('category') and p.get('financial_year')==t.get('financial_year') and p is not t and abs(float(p.get('award_amount') or 0)-float(t.get('award_amount') or 0))<ceiling*.03]
            if related:
                cluster=f"threshold_cluster:{t.get('department')}:{t.get('category')}:{t.get('financial_year')}:{ceiling}"
                g.add_node(cluster,kind='threshold_cluster',illustrative_ceiling=ceiling)
                for item in [t,*related]:
                    node=f"tender:{item.get('tender_id')}"; g.add_node(node,kind='tender',tender_id=item.get('tender_id'))
                    g.add_edge(cluster,node,relationship='possible_threshold_split',source_ref=item.get('source_ref'))
    return g

def bid_text_similarity(bids):
    if not bids:return []
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
        items=[b for b in bids if b.get('bid_text')]
        if len(items)<2:return []
        matrix=TfidfVectorizer().fit_transform([b['bid_text'] for b in items]); by_tender=defaultdict(list)
        for i,item in enumerate(items):by_tender[item.get('tender_id')].append(i)
        matches=[]
        for tender_id,indices in by_tender.items():
            if len(indices)<2:continue
            sims=cosine_similarity(matrix[indices])
            for i in range(len(indices)):
                for j in range(i+1,len(indices)):
                    if sims[i,j]>=.75:
                        a,b=items[indices[i]],items[indices[j]]
                        matches.append({'tender_id':tender_id,'vendor_a':a['vendor'],'vendor_b':b['vendor'],'similarity':round(float(sims[i,j]),3)})
        return matches
    except ImportError:return []
