"""Local CSV/JSON/XLSX/PDF readers. Optional formats fail with actionable messages."""
import csv, json
from pathlib import Path
from schemas import SourceRef

def read_records(path):
    p=Path(path); ext=p.suffix.lower()
    if ext=='.csv':
        with p.open(encoding='utf-8-sig',newline='') as f:
            records=[]
            for i,row in enumerate(csv.DictReader(f),2):
                for key in ('directors','addresses','phones','clauses','attachments'):
                    value=row.get(key)
                    if value and value.lstrip().startswith('['):
                        try:row[key]=json.loads(value)
                        except json.JSONDecodeError:pass
                records.append({**row,'source_ref':SourceRef(p.name,f'row {i}').to_dict()})
            return records
    if ext=='.json':
        data=json.loads(p.read_text(encoding='utf-8'))
        if isinstance(data,dict): data=data.get('records',[data])
        return [{**r,'source_ref':SourceRef(p.name,f'item {i}').to_dict()} for i,r in enumerate(data,1)]
    if ext in ('.xlsx','.xls'):
        if ext=='.xls': raise RuntimeError('Legacy .xls files are not supported; save the workbook as .xlsx')
        try: from openpyxl import load_workbook
        except ImportError as e: raise RuntimeError('Install openpyxl to read Excel files') from e
        book=load_workbook(p,read_only=True,data_only=True); sheet=book.active; rows=sheet.iter_rows(values_only=True)
        headers=[str(value).strip() if value is not None else '' for value in next(rows,())]
        records=[]
        for i,values in enumerate(rows,2):
            row={header:(value if value is not None else '') for header,value in zip(headers,values) if header}
            row['source_ref']=SourceRef(p.name,f'row {i}').to_dict(); records.append(row)
        book.close(); return records
    if ext=='.pdf': return extract_pdf(p)
    raise ValueError(f'Unsupported file type: {ext}')

def extract_pdf(path):
    try: import pdfplumber
    except ImportError as e: raise RuntimeError('Install pdfplumber to read PDFs') from e
    out=[]
    with pdfplumber.open(path) as pdf:
        for n,page in enumerate(pdf.pages,1):
            text=page.extract_text() or ''
            out.append({'text':text,'clauses':extract_clauses(text),'extracted_fields':extract_tender_fields(text),'source_ref':SourceRef(Path(path).name,f'page {n}','page').to_dict()})
    return out

def extract_tender_fields(text):
    import math
    import re
    fields={}
    money=re.search(r'(?:estimated cost|tender value|project cost|value of work)[^\d]{0,40}([\d,]+(?:\.\d+)?)?\s*(crores?|cr|lakhs?)?',text,re.I)
    if money:
        raw_amount=(money.group(1) or '').strip()
        valid_amount=bool(re.fullmatch(r'(?:\d+|\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+)(?:\.\d+)?',raw_amount))
        raw_value=raw_amount.replace(',','') if valid_amount else ''
        unit=(money.group(2) or '').lower()
        value=None
        if raw_value:
            try:
                value=float(raw_value)
            except (ValueError,TypeError,OverflowError):
                value=None
        if value is not None and math.isfinite(value):
            multiplier=10000000 if unit.startswith('crore') or unit=='cr' else 100000 if unit.startswith('lakh') else 1
            amount_inr=value*multiplier
            if math.isfinite(amount_inr): fields['estimated_cost_inr']=amount_inr
    deadline=re.search(r'(?:within|deadline(?:\s+of)?|bid window(?:\s+of)?|submission period(?:\s+of)?)[^\d]{0,24}(\d{1,3})\s*(days|weeks)',text,re.I)
    if deadline: fields['bid_window_days']=int(deadline.group(1))*(7 if deadline.group(2).lower()=='weeks' else 1)
    dates=re.findall(r'\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\b',text)
    if dates: fields['dates_found']=dates
    return fields

def extract_clauses(text):
    import re
    sentences=[s.strip() for s in re.split(r'(?<=[.;])\s+|\n+',text) if len(s.strip())>15]
    terms=('eligib','turnover','experience','manufacturer','years','only','mandatory','certificate','registration')
    return [s for s in sentences if any(t in s.lower() for t in terms)]

def restrictive_clause_flags(clauses):
    terms=('only approved','single manufacturer','at least 10 years','turnover of','specific brand','must be located')
    return [{'clause':c,'reason':'Potentially restrictive wording; review against procurement rules.'} for c in clauses if any(t in c.lower() for t in terms)]

def ingest_file(path,kind,store):
    """Parse a provided file and persist structured rows with source locations."""
    if kind not in {'tender','bid','company','amendment','payment','citizen_report'}: raise ValueError('kind must be tender, bid, company, amendment, payment, or citizen_report')
    rows=read_records(path)
    if Path(path).suffix.lower()=='.pdf':
        return {'kind':'document','records':rows,'restrictive_flags':[flag for page in rows for flag in restrictive_clause_flags(page['clauses'])]}
    from schemas import Tender,Bid,Company,Amendment,Payment,CitizenReport
    model={'tender':Tender,'bid':Bid,'company':Company,'amendment':Amendment,'payment':Payment,'citizen_report':CitizenReport}[kind]
    saved=[]
    for i,row in enumerate(rows,1):
        if kind=='tender' and not row.get('tender_id'): row['tender_id']=f"{Path(path).stem}-{i}"
        if kind=='bid' and (not row.get('tender_id') or not row.get('vendor')): raise ValueError(f'Bid row {i} requires tender_id and vendor')
        if kind=='company' and not row.get('name'): raise ValueError(f'Company row {i} requires name')
        if kind in {'amendment','payment'} and not row.get('tender_id'): raise ValueError(f'{kind.title()} row {i} requires tender_id')
        if kind=='amendment' and not row.get('amendment_id'): row['amendment_id']=f"{Path(path).stem}-amendment-{i}"
        if kind=='payment' and not row.get('payment_id'): row['payment_id']=f"{Path(path).stem}-payment-{i}"
        if kind in {'amendment','payment'}:
            try:row['amount']=float(str(row.get('amount') or '').replace(',','').strip())
            except (ValueError,TypeError,OverflowError) as exc:raise ValueError(f'{kind.title()} row {i} has an invalid amount') from exc
        if kind=='citizen_report' and not row.get('report_id'): row['report_id']=f"{Path(path).stem}-{i}"
        try:row=model.model_validate(row).model_dump()
        except Exception as exc:raise ValueError(f'Invalid {kind} record at row {i}: {exc}') from exc
        store.save(kind,row); saved.append(row)
    return {'kind':kind,'count':len(saved),'records':saved}
