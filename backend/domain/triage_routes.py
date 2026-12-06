"""HTTP API for the loan-desk same-printing misbinding triage.

Primary resources:

* ``/inspection-shifts``                  拆验班（每班名额，默认两本）
* ``/inspection-shifts/{code}/claims``    领册接口（响应自带选册理由）
* ``/inspection-claims/{id}/verdict``      拆验回填对错
* ``/inspection-shifts/{code}/ranking``    按签收采点偏离位置的相似错例排序
* ``/inspection-shifts/{code}/route-impact``  错页波及的借阅路线
* ``/copy-signoffs`` / ``/copy-signoff-points``  原签收照与采点建档

A few alias paths are mounted for the same workflow vocabulary so loan-desk
clients using the natural Chinese-domain resource names reach the same handler.
"""
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from domain import triage
from domain.triage_contracts import (
    BulkSignoffPointsInput,
    CirculatingCopyInput,
    ClaimInput,
    ShiftCreateInput,
    SignoffCreateInput,
    SignoffPointInput,
    VerdictInput,
)

router = APIRouter(tags=["借阅岗错页拆验选册"])

WRITE_ROLES = ("operator", "admin")


def _headers(request: Request) -> dict[str, str]:
    return {key.lower(): value for key, value in request.headers.items()}


def _claim_response(payload: dict) -> JSONResponse:
    return JSONResponse(
        status_code=200 if payload.get("idempotent_replay") else 201,
        content=payload,
    )


# --------------------------------------------------------------------------- #
# Shifts
# --------------------------------------------------------------------------- #

@router.post("/inspection-shifts", status_code=201)
def create_shift(body: ShiftCreateInput, actor=Depends(allow(*WRITE_ROLES))):
    with transaction() as conn:
        return triage.create_shift(conn, body, actor["username"])


@router.get("/inspection-shifts")
def list_shifts(_actor=Depends(allow())):
    with transaction() as conn:
        return {"shifts": triage.list_shifts(conn)}


@router.get("/inspection-shifts/{code}")
def shift_detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return triage.shift_detail(conn, code)


@router.get("/inspection-shifts/{code}/ranking", operation_id="shift_ranking_primary")
@router.get("/inspection-shifts/{code}/rankings", operation_id="shift_rankings_alias")
@router.get("/inspection-shifts/{code}/candidates", operation_id="shift_candidates_alias")
def shift_ranking(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return triage.build_ranking(conn, triage.get_shift(conn, code))


@router.get("/inspection-shifts/{code}/claims")
def shift_claims(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        detail = triage.shift_detail(conn, code)
        return {"shift_code": code, "claims": detail["claims"],
                "claimed_count": detail["claimed_count"], "remaining": detail["remaining"]}


# --------------------------------------------------------------------------- #
# Claims (领册接口)
# --------------------------------------------------------------------------- #

@router.post("/inspection-shifts/{code}/claims")
@router.post("/inspection-shifts/{code}/claim", operation_id="claim_for_shift_singular_alias")
def claim_for_shift(code: str, body: ClaimInput, request: Request,
                    actor=Depends(allow(*WRITE_ROLES))):
    with transaction() as conn:
        payload = triage.claim_next(conn, code, body, actor["username"], _headers(request))
    return _claim_response(payload)


@router.post("/inspection-claims", operation_id="claim_inspection")
@router.post("/inspection/claims", operation_id="claim_inspection_slash_alias")
@router.post("/book-inspections/claim", operation_id="claim_book_inspection_alias")
@router.post("/triage/claims", operation_id="claim_triage_alias")
@router.post("/misbinding-triage/claims", operation_id="claim_misbinding_triage_alias")
def claim_top_level(body: ClaimInput, request: Request,
                   actor=Depends(allow(*WRITE_ROLES))):
    with transaction() as conn:
        payload = triage.claim_top_level(conn, body, actor["username"], _headers(request))
    return _claim_response(payload)


# --------------------------------------------------------------------------- #
# Verdicts (回填对错)
# --------------------------------------------------------------------------- #

@router.post("/inspection-claims/{claim_id}/verdict", status_code=201,
             operation_id="record_inspection_verdict")
@router.post("/inspection-claims/{claim_id}/result", status_code=201,
             operation_id="record_inspection_result_alias")
@router.post("/inspection/claims/{claim_id}/verdict", status_code=201,
             operation_id="record_inspection_verdict_slash_alias")
@router.post("/book-inspections/{claim_id}/verdict", status_code=201,
             operation_id="record_book_inspection_verdict_alias")
def verdict_by_claim(claim_id: int, body: VerdictInput, actor=Depends(allow(*WRITE_ROLES))):
    with transaction() as conn:
        return triage.record_verdict(conn, claim_id, body, actor["username"])


@router.post("/inspection-shifts/{code}/claims/{claim_id}/verdict", status_code=201)
@router.post("/inspection-shifts/{code}/claims/{claim_id}/result", status_code=201,
             operation_id="verdict_in_shift_result_alias")
def verdict_in_shift(code: str, claim_id: int, body: VerdictInput,
                      actor=Depends(allow(*WRITE_ROLES))):
    with transaction() as conn:
        claim = conn.execute(
            "SELECT shift_code FROM inspection_claims WHERE id=%s", (claim_id,)
        ).fetchone()
        if claim is None:
            raise DomainError(404, "Inspection claim not found")
        if claim["shift_code"] != code:
            raise DomainError(404, "Claim does not belong to this inspection shift")
        return triage.record_verdict(conn, claim_id, body, actor["username"])


# --------------------------------------------------------------------------- #
# Route impact and candidate overview
# --------------------------------------------------------------------------- #

@router.get("/inspection-shifts/{code}/route-impact")
def shift_route_impact(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return triage.route_impact(conn, code)


@router.get("/inspection-route-impact", operation_id="inspection_route_impact")
@router.get("/inspection/routes", operation_id="inspection_routes_alias")
@router.get("/misbinding-routes", operation_id="misbinding_routes_alias")
@router.get("/borrowing-route-impact", operation_id="borrowing_route_impact_alias")
def route_impact(shift_code: str | None = Query(default=None), _actor=Depends(allow())):
    with transaction() as conn:
        code = shift_code or triage.latest_shift_code(conn)
        if not code:
            raise DomainError(404, "No inspection shift exists yet")
        return triage.route_impact(conn, code)


@router.get("/inspection-candidates")
def candidates(shift_code: str | None = Query(default=None), _actor=Depends(allow())):
    with transaction() as conn:
        code = shift_code or triage.latest_shift_code(conn)
        if not code:
            raise DomainError(404, "No inspection shift exists yet")
        return triage.build_ranking(conn, triage.get_shift(conn, code))


@router.get("/inspection-copies")
def inspection_copies(edition: str | None = Query(default=None), _actor=Depends(allow())):
    with transaction() as conn:
        return {"copies": triage.copies_overview(conn, edition)}


# --------------------------------------------------------------------------- #
# Circulating copy registry + Sign-off records and capture points
# (原签收照 / 签收采点建档)
# --------------------------------------------------------------------------- #

@router.post("/circulating-copies", status_code=201)
def add_circulating_copy(body: CirculatingCopyInput, _actor=Depends(allow(*WRITE_ROLES))):
    with transaction() as conn:
        return triage.add_copy(conn, body)


@router.post("/copy-signoffs", status_code=201)
def add_signoff(body: SignoffCreateInput, actor=Depends(allow(*WRITE_ROLES))):
    with transaction() as conn:
        return triage.add_signoff(conn, body, actor["username"])


@router.post("/copy-signoff-points", status_code=201)
def add_signoff_point(body: SignoffPointInput, actor=Depends(allow(*WRITE_ROLES))):
    with transaction() as conn:
        return triage.add_point(conn, body, actor["username"])


@router.post("/copy-signoff-points/bulk", status_code=201)
def add_signoff_points_bulk(body: BulkSignoffPointsInput, actor=Depends(allow(*WRITE_ROLES))):
    with transaction() as conn:
        return triage.add_points_bulk(conn, body, actor["username"])
