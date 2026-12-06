"""Seal the same-printing upright leaf after trace, visual and reuse checks."""
from core.errors import DomainError
from domain.bit_weights import corpus, digest
from domain.contracts import Source
from domain.edition_atlas import edition, leaf
from domain.leaf_capture import latest
from domain.loose_leaf_stock import get
from domain.reading_orientation import current
from domain.repair_register import editable


def release(conn, code, proof, actor):
    repair = editable(conn, code)
    latest_scan = latest(conn, code)
    job = conn.execute("SELECT kind,status,result FROM jobs WHERE id=%s", (proof.job_id,)).fetchone()
    if not job or job["kind"] != "match_picture_folio" or job["status"] != "succeeded":
        raise DomainError(409, "A completed folio comparison is required")
    result = job["result"]
    if latest_scan is None or result["repair"] != code or result["sample"] != latest_scan["id"]:
        raise DomainError(409, "Folio comparison must refer to this repair's latest capture")
    candidate = get(conn, latest_scan["loose_leaf"], lock=True)
    if candidate["edition"] != repair["edition"]:
        raise DomainError(409, "A held leaf from another printing cannot be swapped into this copy")
    conn.execute("SELECT 1 FROM picture_editions WHERE code=%s FOR UPDATE", (repair["edition"],)).fetchone()
    edition_ref = edition(conn, repair["edition"])
    if candidate["origin"] == Source.WORKSHOP and edition_ref["copy_policy"] != "workshop_authorized":
        raise DomainError(409, "This printing does not authorize a workshop-reproduced leaf")
    if result["atlas_sha256"] != digest(corpus(conn, repair["edition"])):
        raise DomainError(409, "Atlas reference evidence changed; repeat the shape comparison")
    match = result["nearest"][0]
    if not result["clear_match"] or match["leaf_no"] != repair["leaf_no"] or match["rotation"]:
        raise DomainError(409, "Capture must resolve to the expected page in upright orientation")
    witness = current(conn, latest_scan["id"], proof.orientation_check)
    if not witness["title_upright"] or witness["checked_side"] != leaf(conn, repair["edition"], repair["leaf_no"])["binding_side"]:
        raise DomainError(409, "Binding side and upright reading witness must agree with the atlas")
    if witness["witnessed_by"] == actor:
        raise DomainError(409, "Independent binding authorization is required")
    return conn.execute(
        """
        INSERT INTO binding_releases(repair,loose_leaf,sample,orientation_check,match_job,signed_by)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *
        """, (code, candidate["code"], latest_scan["id"], witness["id"], proof.job_id, actor),
    ).fetchone()


def for_repair(conn, code):
    return conn.execute("SELECT * FROM binding_releases WHERE repair=%s", (code,)).fetchone()
