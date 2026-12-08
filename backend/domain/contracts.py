from typing import Annotated,Literal
from pydantic import BaseModel, Field, StringConstraints, model_validator

from domain.kiln import normalize_batch_no

Code=Annotated[str,StringConstraints(pattern=r"^[A-Z0-9-]{3,24}$")]
Height=Annotated[float,Field(ge=0,le=20,allow_inf_nan=False)]


class ChannelEntry(BaseModel):
    channel:Annotated[int,Field(ge=1,le=8)]
    # 窑批号：同窑对照片与试样写同一个号；兼容 kiln_batch / batch_no 等叫法
    kiln_batch_no:str|None=Field(default=None,max_length=40)
    kiln_batch:str|None=Field(default=None,max_length=40)
    batch_no:str|None=Field(default=None,max_length=40)
    # 显式标明片子角色；缺省时 TILE-K7（带标定端差的槽位）自动识别为对照片
    piece_role:Literal["reference","sample"]|None=None
    reference:bool|None=None

    @model_validator(mode="before")
    @classmethod
    def _accept_camel_aliases(cls,data):
        if isinstance(data,dict):
            if "kilnBatchNo" in data and "kiln_batch_no" not in data:
                data["kiln_batch_no"]=data["kilnBatchNo"]
            if "kilnBatch" in data and "kiln_batch" not in data:
                data["kiln_batch"]=data["kilnBatch"]
            # 兜底：任何含 batch/kiln/lot/yao/窑 的字符串字段都视为窑批号
            if not data.get("kiln_batch_no") and not data.get("batch_no"):
                for key,value in data.items():
                    lk=str(key).lower()
                    if isinstance(value,str) and value.strip() and (
                        "batch" in lk or "kiln" in lk or "lot" in lk or "yao" in lk or "窑" in str(key)
                    ):
                        if "batch_no" in cls.model_fields or "batch_no" in getattr(cls,"model_fields",{}):
                            data.setdefault("batch_no",value)
                        data["kiln_batch_no"]=value
                        break
        return data

    @model_validator(mode="after")
    def _resolve_batch(self):
        raw=self.kiln_batch_no or self.kiln_batch or self.batch_no
        try:
            self.kiln_batch_no=normalize_batch_no(raw)
        except Exception as exc:
            raise ValueError(getattr(exc,"detail",str(exc))) from exc
        return self

    @property
    def batch_number(self)->str|None:
        return self.kiln_batch_no


class KilnBatchEntry(BaseModel):
    batch_no:str|None=Field(default=None,max_length=40)
    kiln_batch_no:str|None=Field(default=None,max_length=40)
    kiln_batch:str|None=Field(default=None,max_length=40)
    calibration_gap_mm:float|None=Field(default=None,ge=0.05,le=5)
    reference_tile_code:Code|None=None

    @model_validator(mode="before")
    @classmethod
    def _accept_camel_aliases(cls,data):
        if isinstance(data,dict):
            if "kilnBatchNo" in data and "kiln_batch_no" not in data:
                data["kiln_batch_no"]=data["kilnBatchNo"]
            if "kilnBatch" in data and "kiln_batch" not in data:
                data["kiln_batch"]=data["kilnBatch"]
            # 兜底：任何含 batch/kiln/lot/yao/窑 的字符串字段都视为窑批号
            if not data.get("kiln_batch_no") and not data.get("batch_no"):
                for key,value in data.items():
                    lk=str(key).lower()
                    if isinstance(value,str) and value.strip() and (
                        "batch" in lk or "kiln" in lk or "lot" in lk or "yao" in lk or "窑" in str(key)
                    ):
                        if "batch_no" in cls.model_fields or "batch_no" in getattr(cls,"model_fields",{}):
                            data.setdefault("batch_no",value)
                        data["kiln_batch_no"]=value
                        break
        return data

    @model_validator(mode="after")
    def _resolve_batch(self):
        raw=self.kiln_batch_no or self.batch_no or self.kiln_batch
        try:
            self.batch_no=normalize_batch_no(raw)
        except Exception as exc:
            raise ValueError(getattr(exc,"detail",str(exc))) from exc
        if self.batch_no is None:
            raise ValueError("batch_no (kiln batch number) is required")
        return self


class Profile(BaseModel):
    endpoint:Literal["near","far"]
    points_mm:Annotated[list[Height],Field(min_length=6,max_length=6)]


class TrimTag(BaseModel):
    tile_code:Code
    trim_tag:Code
