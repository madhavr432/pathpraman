from typing import Literal, Any
from pydantic import BaseModel, ConfigDict, Field, model_validator
RunStatus=Literal['queued','processing','completed','completed_with_warnings','failed']
IngestionStatus=Literal['queued','processing','processed','uncertain','failed','protected']
Severity=Literal['critical','major','minor','advisory']
Tier=Literal['tier_1','tier_2','tier_3']
ReviewStatus=Literal['pending','confirmed','dismissed','edited','needs_info']
Decision=Literal['confirm','dismiss','edit_digit','needs_info']
FindingStatus=Literal['potential_discrepancy','confirmed_document_difference','needs_review','extraction_uncertain','evidence_pending','not_evaluated','no_issue_detected','pass','fail','exception']
ExtractionStatus=Literal['verified','ocr_verified','uncertain','failed']
SourceRole=Literal['source_a','source_b','supporting_rule']
class StrictModel(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
class UploadedFile(StrictModel):
    original_name:str=Field(min_length=1)
    relative_path:str=Field(min_length=1)
    extension:str=Field(min_length=1)
    size_bytes:int=Field(ge=0)
    sha256:str=Field(pattern=r'^[a-fA-F0-9]{64}$')
    detected_type:str|None=None
    page_count:int|None=Field(default=None,ge=0)
    sheet_count:int|None=Field(default=None,ge=0)
    slide_count:int|None=Field(default=None,ge=0)
    ingestion_status:IngestionStatus='queued'
    error_message:str|None=None
    metadata:dict[str,Any]=Field(default_factory=dict)
class Source(StrictModel):
    file_id:str
    source_label:str=Field(min_length=1)
    source_role:SourceRole|None=None
    sort_order:int=Field(default=0,ge=0)
    page_number:int|None=Field(default=None,ge=1)
    sheet_name:str|None=None
    cell_ref:str|None=None
    slide_number:int|None=Field(default=None,ge=1)
    source_locator:str|None=None
    feature_id:str|None=None
    extracted_value:str|None=None
    evidence_relative_path:str|None=None
    bbox:list[float]|None=None
    extraction_status:Literal['verified','unverified','uncertain']='unverified'
    @model_validator(mode='after')
    def locator(self):
        if not any((self.page_number,self.sheet_name,self.slide_number,self.feature_id,self.source_locator)): raise ValueError('source locator required')
        if self.cell_ref and not self.sheet_name: raise ValueError('cell requires sheet')
        if self.bbox is not None and (len(self.bbox)!=4 or self.bbox[0]>=self.bbox[2] or self.bbox[1]>=self.bbox[3]): raise ValueError('invalid bbox')
        return self
class Finding(StrictModel):
    run_id:str
    domain:str=Field(min_length=1)
    severity:Severity
    tier:Tier='tier_1'
    status:FindingStatus='needs_review'
    title:str=Field(min_length=1)
    description:str=''
    code_clause_ref:str|None=None
    requirement_id:str|None=None
    confidence:float|None=Field(default=None,ge=0,le=1)
    rule_or_method:str=Field(min_length=1)
    suggested_action:str|None=None
    applicability_assumptions:str|None=None
    extraction_status:ExtractionStatus='verified'
class OfficerDecision(StrictModel):
    decision:Decision
    decided_by:str=Field(min_length=1)
    edited_value:str|None=None
    comment:str|None=None
    @model_validator(mode='after')
    def edit(self):
        if self.decision=='edit_digit' and not (self.edited_value and self.edited_value.strip()): raise ValueError('edit_digit requires edited_value')
        if self.decision!='edit_digit' and self.edited_value is not None: raise ValueError('only edit_digit accepts edited_value')
        return self
class FindingResponse(StrictModel):
    finding_id:str
    run_id:str
    domain:str
    severity:Severity
    tier:Tier
    status:FindingStatus
    title:str
    description:str
    code_clause_ref:str|None=None
    confidence:float|None=None
    review_status:ReviewStatus
    source_a:dict|None=None
    source_b:dict|None=None
    value_a:str|None=None
    value_b:str|None=None
    evidence_crop_path:str|None=None
    sources:list[dict]=Field(default_factory=list)
    rule_or_method:str
    suggested_action:str|None=None
    applicability_assumptions:str|None=None
    extraction_status:ExtractionStatus='verified'
    created_at:str
