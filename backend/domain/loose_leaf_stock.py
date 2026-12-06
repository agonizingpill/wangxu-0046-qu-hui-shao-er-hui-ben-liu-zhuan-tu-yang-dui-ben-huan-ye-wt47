"""Track the provenance of candidate loose pages separately from appearance."""
from core.errors import DomainError


def add(conn, body):
    return conn.execute(
        """
        INSERT INTO loose_leaves(code,edition,origin,origin_ref)
        VALUES (%s,%s,%s,%s) RETURNING *
        """, (body.code, body.edition, body.origin, body.origin_ref),
    ).fetchone()


def get(conn, code, lock=False):
    q = "SELECT * FROM loose_leaves WHERE code=%s"
    if lock:
        q += " FOR UPDATE"
    result = conn.execute(q, (code,)).fetchone()
    if result is None:
        raise DomainError(404, "Loose picture-book leaf not found")
    return result
