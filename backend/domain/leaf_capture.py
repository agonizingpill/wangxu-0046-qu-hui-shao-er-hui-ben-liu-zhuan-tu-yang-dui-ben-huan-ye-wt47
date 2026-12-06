"""Append offline shape-bit samples to a repair and read its latest physical capture."""
from core.errors import DomainError
from domain.loose_leaf_stock import get as physical_leaf
from domain.repair_register import editable


def capture(conn, code, body):
    editable(conn, code)
    physical_leaf(conn, body.loose_leaf)
    return conn.execute(
        """
        INSERT INTO leaf_samples(repair,loose_leaf,scan_ref,shape_bits)
        VALUES (%s,%s,%s,%s) RETURNING *
        """, (code, body.loose_leaf, body.scan_ref, body.shape_bits),
    ).fetchone()


def sample(conn, repair, value):
    row = conn.execute("SELECT * FROM leaf_samples WHERE id=%s AND repair=%s", (value, repair)).fetchone()
    if not row:
        raise DomainError(409, "Shape sample does not belong to this repair")
    return row


def latest(conn, code):
    return conn.execute("SELECT * FROM leaf_samples WHERE repair=%s ORDER BY id DESC LIMIT 1", (code,)).fetchone()
