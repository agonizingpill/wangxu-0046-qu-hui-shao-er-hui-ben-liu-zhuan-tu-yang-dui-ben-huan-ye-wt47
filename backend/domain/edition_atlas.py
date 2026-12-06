"""Resolve exact printings and keep their synthetic atlas fingerprints."""
from core.errors import DomainError


def edition(conn, code):
    result = conn.execute(
        """
        SELECT e.*,t.title FROM picture_editions e JOIN picture_titles t ON t.code=e.title_code WHERE e.code=%s
        """, (code,),
    ).fetchone()
    if not result:
        raise DomainError(404, "Picture-book printing not found")
    return result


def leaf(conn, edition_code, position):
    row = conn.execute("SELECT * FROM atlas_leaves WHERE edition=%s AND leaf_no=%s", (edition_code, position)).fetchone()
    if row is None:
        raise DomainError(409, "No atlas leaf at that position in this exact printing")
    return row


def list_atlas(conn, code):
    return conn.execute("SELECT * FROM atlas_leaves WHERE edition=%s ORDER BY leaf_no", (code,)).fetchall()


def add_replicate(conn, code, position, body):
    leaf(conn, code, position)
    conn.execute("SELECT 1 FROM picture_editions WHERE code=%s FOR UPDATE", (code,)).fetchone()
    return conn.execute(
        "INSERT INTO atlas_replicates(edition,leaf_no,sample_ref,shape_bits) VALUES (%s,%s,%s,%s) RETURNING *",
        (code, position, body.sample_ref, body.shape_bits),
    ).fetchone()
