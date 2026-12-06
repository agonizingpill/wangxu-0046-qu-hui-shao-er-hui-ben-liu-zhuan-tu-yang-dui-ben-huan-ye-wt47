"""Request models for the loan-desk misbinding triage workflow.

The workflow vocabulary mirrors the domain language of the task: 班(shift),
岗(station/post), 领册声明(claim with idempotent request key) and 拆验回填
(verdict).  Alias choices keep the API tolerant of the natural field names
used by loan-desk clients.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic import AliasChoices

CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]+$"
BITS_PATTERN = r"^[01]{24}$"


class TriageInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")


class ShiftCreateInput(TriageInput):
    code: str | None = Field(
        default=None, min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("code", "shift_code", "shift_id", "batch_code"),
    )
    title: str | None = Field(default=None, max_length=120)
    anchor_copy: str = Field(
        min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices(
            "anchor_copy", "anchor", "anchor_code", "returned_copy", "returned_copy_code",
            "fault_copy", "source_copy", "wrong_copy",
        ),
    )
    anchor_repair: str | None = Field(
        default=None, min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("anchor_repair", "repair_code", "case_code", "repair"),
    )
    edition: str | None = Field(
        default=None, min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("edition", "edition_code", "printing"),
    )
    quota: int = Field(
        default=2, ge=1, le=64,
        validation_alias=AliasChoices(
            "quota", "capacity", "book_limit", "limit", "max_books", "book_quota",
            "shift_quota", "quota_per_shift", "per_shift",
        ),
    )


class ClaimInput(TriageInput):
    shift_code: str | None = Field(
        default=None, min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("shift_code", "shift", "shift_id", "batch_code", "code"),
    )
    anchor_copy: str | None = Field(
        default=None, min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices(
            "anchor_copy", "anchor", "anchor_code", "returned_copy", "returned_copy_code",
            "fault_copy", "source_copy", "wrong_copy",
        ),
    )
    anchor_repair: str | None = Field(
        default=None, min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("anchor_repair", "repair_code", "case_code", "repair"),
    )
    quota: int | None = Field(
        default=None, ge=1, le=64,
        validation_alias=AliasChoices(
            "quota", "capacity", "book_limit", "limit", "max_books", "book_quota",
            "shift_quota", "quota_per_shift", "per_shift",
        ),
    )
    title: str | None = Field(default=None, max_length=120)
    station: str | None = Field(
        default=None, max_length=64,
        validation_alias=AliasChoices(
            "station", "post", "desk", "station_id", "post_id", "desk_id", "workstation", "seat", "lane",
        ),
    )
    idempotency_key: str | None = Field(
        default=None, max_length=128,
        validation_alias=AliasChoices(
            "idempotency_key", "idempotencyKey", "request_key", "requestKey", "key",
            "request_id", "requestId", "client_request_id", "idem_key", "dedup_key",
        ),
    )


class VerdictInput(TriageInput):
    result: Literal["correct", "wrong"] | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "result", "verdict", "outcome", "conclusion", "check_result", "inspection_result",
        ),
    )
    correct: bool | None = Field(
        default=None, validation_alias=AliasChoices("correct", "is_correct", "ok", "passed"),
    )
    wrong: bool | None = Field(
        default=None, validation_alias=AliasChoices("wrong", "is_wrong", "misbound", "faulty"),
    )
    found_leaf_no: int | None = Field(
        default=None, ge=1, le=64,
        validation_alias=AliasChoices("found_leaf_no", "leaf_no", "wrong_leaf_no", "misplaced_leaf", "page"),
    )
    detail: str = Field(
        default="", max_length=2000,
        validation_alias=AliasChoices("detail", "note", "comment", "remark", "notes"),
    )

    def normalized_result(self) -> str:
        if self.result is not None:
            return self.result
        if self.wrong is True or self.correct is False:
            return "wrong"
        if self.correct is True or self.wrong is False:
            return "correct"
        raise ValueError("verdict result must be 'correct' or 'wrong'")


class SignoffCreateInput(TriageInput):
    copy_code: str = Field(
        min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("copy_code", "copy", "copy_code_value"),
    )
    signoff_ref: str | None = Field(
        default=None, min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("signoff_ref", "signoff_no", "receipt_ref", "receipt_no", "ref"),
    )
    signed_by: str | None = Field(default=None, max_length=40)
    note: str = Field(default="", max_length=1000)
    signed_at: str | None = Field(default=None, max_length=40)


class SignoffPointInput(TriageInput):
    copy_code: str = Field(
        min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("copy_code", "copy"),
    )
    leaf_no: int = Field(
        ge=1, le=64,
        validation_alias=AliasChoices("leaf_no", "position", "page_no", "page"),
    )
    shape_bits: str = Field(
        pattern=BITS_PATTERN,
        validation_alias=AliasChoices("shape_bits", "bits", "pattern", "fingerprint"),
    )
    signoff_ref: str | None = Field(
        default=None, min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("signoff_ref", "receipt_ref"),
    )


class BulkSignoffPointsInput(TriageInput):
    points: list[SignoffPointInput] = Field(min_length=1, max_length=512)


class CirculatingCopyInput(TriageInput):
    code: str = Field(min_length=2, max_length=56, pattern=CODE_PATTERN)
    edition: str = Field(
        min_length=2, max_length=56, pattern=CODE_PATTERN,
        validation_alias=AliasChoices("edition", "edition_code", "printing"),
    )
    lending_route: str = Field(
        min_length=1, max_length=120,
        validation_alias=AliasChoices("lending_route", "route", "borrowing_route", "loan_route"),
    )
