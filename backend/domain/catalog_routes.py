"""Expose printings, synthetic shape atlas and loose-page intake."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import edition_atlas, loose_leaf_stock
from domain.contracts import LooseLeafInput, ReplicateInput

router = APIRouter(tags=["绘本印次与图样谱"])


@router.get("/picture-editions/{code}")
def atlas(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return {"edition": edition_atlas.edition(conn, code), "atlas": edition_atlas.list_atlas(conn, code)}


@router.get("/circulating-copies")
def copies(_actor=Depends(allow())):
    with transaction() as conn:
        return {"copies": conn.execute("SELECT * FROM circulating_copies ORDER BY code LIMIT 100").fetchall()}


@router.post("/loose-leaves", status_code=201)
def leaf(body: LooseLeafInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return loose_leaf_stock.add(conn, body)


@router.post("/picture-editions/{code}/atlas/{position}/replicates", status_code=201)
def replicate(code: str, position: int, body: ReplicateInput, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return edition_atlas.add_replicate(conn, code, position, body)
