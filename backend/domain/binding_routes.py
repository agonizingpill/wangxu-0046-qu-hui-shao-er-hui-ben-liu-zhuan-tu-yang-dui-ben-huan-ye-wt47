"""Track held circulation copies through shape matching and authorized rebinding."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import binding_release, leaf_capture, matching_jobs, reading_orientation, repair_register
from domain.contracts import BindInput, OrientationInput, QueryInput, RepairInput, SampleInput

router = APIRouter(tags=["图样匹配、阅读朝向与装页"])


@router.post("/binding-repairs", status_code=201)
def new_case(body: RepairInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return repair_register.enter(conn, body, actor["username"])


@router.get("/binding-repairs/{code}")
def status(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return {"repair": repair_register.get(conn, code), "sample": leaf_capture.latest(conn, code),
                "release": binding_release.for_repair(conn, code)}


@router.post("/binding-repairs/{code}/samples", status_code=201)
def capture(code: str, body: SampleInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return leaf_capture.capture(conn, code, body)


@router.post("/binding-repairs/{code}/matching", status_code=202)
def match(code: str, body: QueryInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return matching_jobs.submit(conn, code, body.sample_id)


@router.post("/binding-repairs/{code}/orientation", status_code=201)
def orientation(code: str, body: OrientationInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return reading_orientation.attest(conn, code, body, actor["username"])


@router.post("/binding-repairs/{code}/release", status_code=201)
def release(code: str, body: BindInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return binding_release.release(conn, code, body, actor["username"])
