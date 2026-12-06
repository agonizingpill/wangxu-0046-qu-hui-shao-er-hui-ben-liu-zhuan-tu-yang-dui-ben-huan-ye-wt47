"""Capture human upright-title recognition and a physical binding side witness."""
from core.errors import DomainError
from domain.leaf_capture import sample
from domain.repair_register import editable


def attest(conn, code, body, actor):
    editable(conn, code)
    sample(conn, code, body.sample_id)
    return conn.execute(
        """
        INSERT INTO reading_orientation_checks(sample,checked_side,title_upright,guide_ref,witnessed_by)
        VALUES (%s,%s,%s,%s,%s) RETURNING *
        """, (body.sample_id, body.checked_side, body.title_upright, body.guide_ref, actor),
    ).fetchone()


def current(conn, sample_id, witness_id):
    reading = conn.execute(
        "SELECT * FROM reading_orientation_checks WHERE sample=%s ORDER BY id DESC LIMIT 1", (sample_id,),
    ).fetchone()
    if reading is None or reading["id"] != witness_id:
        raise DomainError(409, "Current physical reading orientation must be checked")
    return reading
