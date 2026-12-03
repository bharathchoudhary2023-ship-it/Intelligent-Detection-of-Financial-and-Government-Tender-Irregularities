"""Create repeatable, multi-department demo ledgers with traceable scenarios."""
import csv
import hashlib
import json
from pathlib import Path

YEARS=('2023-24','2024-25','2025-26')
PORTFOLIO={
    'Public Works':('PWD',{'Road Resurfacing':(20_000_000,'ROAD'),'Bridge Works':(72_000_000,'BRG')}),
    'Health':('HED',{'Medical Supplies':(8_000_000,'MED'),'Hospital Renovation':(38_000_000,'HOSP')}),
    'Education':('EDU',{'School Upgrade':(16_000_000,'SCH'),'IT Equipment':(5_000_000,'IT')}),
}
VENDORS={
    'Road Resurfacing':['Apex Infra Pvt Ltd','Zenith Roadworks','River Roadworks Ltd','Civic Roads LLP'],
    'Bridge Works':['Highland Engineering','Apex Infrastructure','Civic Structures Ltd','Northspan Projects'],
    'Medical Supplies':['MedAxis Healthcare','Swasthya Medicals Pvt Ltd','Careline Devices Ltd','Aarogya Systems'],
    'Hospital Renovation':['Buildwell Projects','Civic Structures Ltd','Metro Works LLP','Northspan Projects'],
    'School Upgrade':['Buildwell Projects','EduConstruct Pvt Ltd','Saras Infrastructure','Metro Works LLP'],
    'IT Equipment':['Digital Systems India','Techline Supplies','Aarogya Systems','Vertex IT Pvt Ltd'],
}

def _write_json(root,name,rows):
    (root/name).write_text(json.dumps(rows,indent=2,ensure_ascii=False),encoding='utf-8')

def _write_csv(root,name,rows):
    if not rows:return
    with (root/name).open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in row.items()})

def _write_xlsx(root,name,sheet_name,rows):
    try: from openpyxl import Workbook
    except ImportError:return
    book=Workbook(); sheet=book.active; sheet.title=sheet_name
    if rows:
        sheet.append(list(rows[0]))
        for row in rows:sheet.append([json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for v in row.values()])
    book.save(root/name)

def _stable_int(value):return int.from_bytes(hashlib.sha256(value.encode('utf-8')).digest()[:4],'big')

def _write_sample_pdf(root):
    try: from reportlab.pdfgen import canvas
    except ImportError:return
    pdf=canvas.Canvas(str(root/'sample_tender.pdf')); pdf.setTitle('SATARKA Sample Tender')
    lines=[
        'Public Works Department - Sample Tender Notice',
        'Tender ID: PWD-2025-0842 | Road Resurfacing | FY 2025-26',
        'Road resurfacing works include preparation, compaction, and quality testing.',
        'Eligibility: bidders should demonstrate relevant road works experience and GST registration.',
        'Bids must be submitted within 28 days. Estimated cost: INR 2.20 crore.',
        'Only approved manufacturers may supply bitumen. Review this restriction for competition impact.',
    ]
    for page_start in (0,3):
        y=780
        for line in lines[page_start:page_start+3]:pdf.drawString(55,y,line); y-=28
        if page_start==0:pdf.showPage()
    pdf.save()

def generate(output_dir='data'):
    """Generate 500 tenders across departments, categories, and three financial years."""
    root=Path(output_dir); root.mkdir(parents=True,exist_ok=True)
    tenders=[]; bids=[]; amendments=[]; payments=[]; companies_by_name={}; reports=[]
    old_ids={('Public Works','Road Resurfacing','2025-26',0):'PWD-2025-0842',
             ('Public Works','Road Resurfacing','2025-26',1):'PWD-2025-0810',
             ('Public Works','Road Resurfacing','2025-26',2):'PWD-2025-0788',
             ('Public Works','Bridge Works','2025-26',0):'PWD-2025-0911'}
    group_number=0
    for department,(dept_code,categories) in PORTFOLIO.items():
        for category,(base,cat_code) in categories.items():
            suppliers=VENDORS[category]
            for year_index,year in enumerate(YEARS):
                project_count=28 if group_number<14 else 27; group_number+=1
                inflation=1.0+year_index*.055
                for index in range(project_count):
                    special=old_ids.get((department,category,year,index))
                    tender_id=special or f'{dept_code}-{year[:4]}-{cat_code}-{index+1:03d}'
                    vendor=suppliers[index%3]
                    estimated=round(base*inflation*(1+(index%5)*.0125),2)
                    award=round(estimated*(.91+(index%4)*.018),2)
                    bid_window=30-(index%4)*3; bid_count=3
                    amendment=0.0
                    if index==6: amendment=round(award*.04,2)  # Ordinary documented scope variation.
                    if tender_id=='PWD-2025-0842':
                        estimated=22_000_000; award=21_000_000; amendment=9_200_000; bid_count=3; bid_window=28
                    if tender_id=='PWD-2025-0911':
                        estimated=88_000_000; award=86_000_000; bid_count=3; bid_window=30
                    final_payment=round(award+amendment,2)
                    source={'file':'awards.csv','location':f'row {len(tenders)+2}','kind':'record'}
                    tender={'tender_id':tender_id,'department':department,'category':category,'financial_year':year,
                        'title':f'{category} package {index+1:03d}','estimated_cost':estimated,'awarded_vendor':vendor,
                        'award_amount':award,'bid_count':bid_count,'bid_window_days':bid_window,
                        'amendment_amount':amendment,'payment_amount':final_payment,
                        'market_index_factor':round(inflation,3),'source_ref':source}
                    tenders.append(tender)
                    for name in suppliers:
                        if name not in companies_by_name:
                            stable_id=_stable_int(name)
                            companies_by_name[name]={'name':name,'directors':[f'DIN-{stable_id%900000+100000:06d}'],
                                'addresses':[f'{stable_id%80+1} Industrial Road'],'phones':[f'90000{stable_id%100000:05d}'],
                                'source_ref':{'file':'company_registry.csv','location':f'row {len(companies_by_name)+2}'}}
                    # Inject a cross-company director/address ring among the featured road bidders.
                    if category=='Road Resurfacing' and department=='Public Works':
                        for linked in ('Apex Infra Pvt Ltd','Zenith Roadworks'):
                            companies_by_name[linked]['directors']=['DIN-094812']; companies_by_name[linked]['addresses']=['#44 Main Road']
                    bid_names=list(suppliers[:3]); winner_index=index%3; bid_names=bid_names[winner_index:]+bid_names[:winner_index]
                    bid_amounts=[award,round(award*1.03,2),round(award*1.14,2)]
                    if tender_id=='PWD-2025-0842':
                        bid_names=['Apex Infra Pvt Ltd','Zenith Roadworks','River Roadworks Ltd']; bid_amounts=[21_000_000,21_630_000,24_000_000]
                    for vendor_name,amount in zip(bid_names,bid_amounts):
                        bids.append({'tender_id':tender_id,'vendor':vendor_name,'amount':amount,
                            'bid_text':f'Offer for {category} project {tender_id}. Includes documented scope, quality inspection, delivery, and completion schedule.',
                            'source_ref':{'file':'bids.csv','location':f'row {len(bids)+2}','kind':'record'}})
                    if amendment:
                        amendments.append({'amendment_id':f'AMD-{tender_id}-01','tender_id':tender_id,'amount':amendment,
                            'reason':'Approved scope variation' if tender_id!='PWD-2025-0842' else 'Injected post-award increase for audit demonstration',
                            'source_ref':{'file':'amendments.csv','location':f'row {len(amendments)+2}','kind':'record'}})
                    payments.append({'payment_id':f'PAY-{tender_id}-FINAL','tender_id':tender_id,'milestone':'final payment',
                        'amount':final_payment,'source_ref':{'file':'payments.csv','location':f'row {len(payments)+2}','kind':'record'}})
    # An alias row demonstrates fuzzy name resolution while preserving registry provenance.
    companies_by_name['Apex Infrastructure']={'name':'Apex Infrastructure','directors':['DIN-094812'],'addresses':['#44 Main Road'],
        'phones':['9000000101'],'source_ref':{'file':'company_registry.csv','location':f'row {len(companies_by_name)+2}'} }
    companies=list(companies_by_name.values())
    reports=[{'report_id':f'JR-{i}','tender_id':'PWD-2025-0842',
        'text':f'Road resurfacing quality is poor at independent site segment {i}.','issue_tag':'quality','language':'en',
        'location':f'road segment {i}','reporter_hash':f'demo-citizen-{i}',
        'source_ref':{'file':'citizen_reports.json','location':f'item {i}','kind':'ground'}} for i in range(1,4)]
    ledgers={'tenders.json':tenders,'companies.json':companies,'bids.json':bids,
        'amendments.json':amendments,'payments.json':payments,'citizen_reports.json':reports}
    for name,rows in ledgers.items():_write_json(root,name,rows)
    for name,rows in [('awards.csv',tenders),('company_registry.csv',companies),('bids.csv',bids),
        ('amendments.csv',amendments),('payments.csv',payments)]:_write_csv(root,name,rows)
    _write_xlsx(root,'awards.xlsx','Awards',tenders)
    _write_xlsx(root,'bids.xlsx','Bids',bids)
    _write_xlsx(root,'payments.xlsx','Payments',payments)
    _write_sample_pdf(root)
    manifest={'dataset_version':'satarka-demo-3','tender_count':len(tenders),'bid_count':len(bids),'company_count':len(companies),
        'amendment_count':len(amendments),'payment_count':len(payments),'citizen_report_count':len(reports),
        'departments':sorted({t['department'] for t in tenders}),'financial_years':list(YEARS),
        'injected_case':'PWD-2025-0842','benign_specialty_case':'PWD-2025-0911'}
    _write_json(root,'manifest.json',[manifest])
    return root

if __name__=='__main__': print(f'Demo dataset written to {generate()}')
