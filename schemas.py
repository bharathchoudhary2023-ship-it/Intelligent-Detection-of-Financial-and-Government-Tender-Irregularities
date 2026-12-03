"""Pydantic models shared by ingestion, analytics, and agent tools."""
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

class SatarkaModel(BaseModel):
    model_config=ConfigDict(extra='allow',allow_inf_nan=False)
    def __init__(self,*args,**data):
        fields=type(self).model_fields
        if len(args)>len(fields):raise TypeError(f'{type(self).__name__} accepts at most {len(fields)} positional arguments')
        for name,value in zip(fields,args):
            if name in data:raise TypeError(f'{name} was supplied more than once')
            data[name]=value
        super().__init__(**data)
    def to_dict(self):return self.model_dump()

class SourceRef(SatarkaModel):
    file:str=Field(min_length=1)
    location:str=Field(min_length=1)
    kind:str='record'

class Tender(SatarkaModel):
    tender_id:str
    department:str
    category:str
    financial_year:str
    title:str
    estimated_cost:float=Field(ge=0)
    awarded_vendor:str
    award_amount:float=Field(ge=0)
    award_date:str=''
    bid_deadline:str=''
    bid_window_days:int=Field(default=30,ge=0)
    bid_count:int=Field(default=3,ge=0)
    amendment_amount:float=Field(default=0.0,ge=0)
    payment_amount:float=Field(default=0.0,ge=0)
    clauses:list[str]=Field(default_factory=list)
    source_ref:SourceRef=Field(default_factory=lambda:SourceRef(file='unknown',location='record'))

class Bid(SatarkaModel):
    tender_id:str
    vendor:str
    amount:float=Field(ge=0)
    bid_text:str=''
    source_ref:SourceRef=Field(default_factory=lambda:SourceRef(file='unknown',location='record'))

class Amendment(SatarkaModel):
    amendment_id:str
    tender_id:str
    amount:float=Field(ge=0)
    reason:str=''
    source_ref:SourceRef=Field(default_factory=lambda:SourceRef(file='unknown',location='record'))

class Payment(SatarkaModel):
    payment_id:str
    tender_id:str
    amount:float=Field(ge=0)
    milestone:str=''
    source_ref:SourceRef=Field(default_factory=lambda:SourceRef(file='unknown',location='record'))

class Company(SatarkaModel):
    name:str
    directors:list[str]=Field(default_factory=list)
    addresses:list[str]=Field(default_factory=list)
    phones:list[str]=Field(default_factory=list)
    source_ref:SourceRef=Field(default_factory=lambda:SourceRef(file='unknown',location='record'))

class CitizenReport(SatarkaModel):
    report_id:str
    tender_id:str
    text:str
    issue_tag:str
    language:str='en'
    location:str=''
    reporter_hash:str=''
    submitted_at:str=''
    attachments:list[str]=Field(default_factory=list)
    source_ref:SourceRef=Field(default_factory=lambda:SourceRef(file='citizen_portal',location='submission',kind='ground'))

class Evidence(SatarkaModel):
    signal:str
    detail:str
    source_refs:list[dict[str,Any]]=Field(default_factory=list)
    benign_checks:list[str]=Field(default_factory=list)
    points:float=0
