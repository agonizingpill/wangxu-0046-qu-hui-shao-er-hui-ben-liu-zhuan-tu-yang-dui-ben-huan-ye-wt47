"""Typed folio circulation, visual fingerprint and upright-reading evidence."""
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Code = Annotated[str, Field(min_length=2, max_length=56, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]+$")]
Bits = Annotated[str, Field(pattern=r"^[01]{24}$")]


class Fault(StrEnum):
    MISSING = "missing"
    MISBOUND = "misbound"


class Source(StrEnum):
    DONOR = "donor"
    WORKSHOP = "workshop_copy"


class Side(StrEnum):
    LEFT = "left"
    RIGHT = "right"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RepairInput(Input):
    code: Code
    copy_code: Code
    leaf_no: int = Field(ge=1, le=64)
    fault: Fault


class LooseLeafInput(Input):
    code: Code
    edition: Code
    origin: Source
    origin_ref: Code


class SampleInput(Input):
    loose_leaf: Code
    scan_ref: Code
    shape_bits: Bits


class QueryInput(Input):
    sample_id: int = Field(gt=0)


class OrientationInput(Input):
    sample_id: int = Field(gt=0)
    checked_side: Side
    title_upright: bool
    guide_ref: Code


class BindInput(Input):
    job_id: int = Field(gt=0)
    orientation_check: int = Field(gt=0)


class ReplicateInput(Input):
    sample_ref: Code
    shape_bits: Bits
