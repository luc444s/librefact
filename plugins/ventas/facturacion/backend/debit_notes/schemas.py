from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, model_validator
class DebitNoteLineCreate(BaseModel):
    model_config=ConfigDict(extra="forbid"); source_item_id:str=Field(min_length=1,max_length=36); amount:Decimal=Field(gt=0)
class DebitNoteCreate(BaseModel):
    model_config=ConfigDict(extra="forbid"); affected_document_id:str=Field(min_length=1,max_length=36); series:str=Field(pattern=r"^[A-Z0-9]{1,4}$"); reason_code:str=Field(pattern=r"^(01|02|03)$"); reason:str=Field(min_length=3,max_length=500); amount:Decimal|None=Field(default=None,gt=0); lines:list[DebitNoteLineCreate]|None=None
    @model_validator(mode="after")
    def modality(self):
        if (self.amount is None)==(not self.lines): raise ValueError("Debe enviar exactamente monto global o líneas")
        if self.reason_code in ("01","03") and self.lines: raise ValueError("El motivo solo admite cargo global")
        return self
class DebitNoteRead(BaseModel):
    model_config=ConfigDict(from_attributes=True); id:str; affected_document_id:str; environment:str; document_type:str; series:str; number:int; currency:str; reason_code:str; reason:str; affected_series:str; affected_number:int; total:Decimal; taxable:Decimal; igv:Decimal; mechanism:str; catalog_version:str; transport_status:str; tax_status:str; cdr_code:str|None; xml_hash:str|None; pdf_hash:str|None; cdr_hash:str|None; has_xml:bool; has_pdf:bool; has_cdr:bool; created_at:datetime
class ArtifactRead(BaseModel): filename:str; mime_type:str; content_base64:str
