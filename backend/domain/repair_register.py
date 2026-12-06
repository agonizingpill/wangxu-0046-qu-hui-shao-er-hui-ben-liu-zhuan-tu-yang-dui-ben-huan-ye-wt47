"""Pair a repair slate with the exact circulating copy and its expected folio."""
from core.errors import DomainError
from domain.edition_atlas import leaf


def enter(conn, body, actor):
    copy = conn.execute("SELECT * FROM circulating_copies WHERE code=%s FOR UPDATE", (body.copy_code,)).fetchone()
    if not copy:
        raise DomainError(404, "Circulating picture-book copy not found")
    leaf(conn, copy["edition"], body.leaf_no)
    collision = conn.execute(
        """
        SELECT 1 FROM repair_cases r LEFT JOIN binding_releases b ON r.code=b.repair
        WHERE r.copy_code=%s AND r.leaf_no=%s AND b.repair IS NULL LIMIT 1
        """, (body.copy_code, body.leaf_no),
    ).fetchone()
    if collision:
        raise DomainError(409, "This physical slot already has an open repair")
    return conn.execute(
        "INSERT INTO repair_cases(code,copy_code,leaf_no,fault,opened_by) VALUES (%s,%s,%s,%s,%s) RETURNING *",
        (body.code, body.copy_code, body.leaf_no, body.fault, actor),
    ).fetchone()


def get(conn, code, lock=False):
    query = """
    SELECT r.*,c.edition,c.lending_route FROM repair_cases r
    JOIN circulating_copies c ON c.code=r.copy_code WHERE r.code=%s
    """
    if lock:
        query += " FOR UPDATE OF r"
    result = conn.execute(query, (code,)).fetchone()
    if not result:
        raise DomainError(404, "Binding repair record not found")
    return result


def editable(conn, code):
    slate = get(conn, code, lock=True)
    if conn.execute("SELECT 1 FROM binding_releases WHERE repair=%s", (code,)).fetchone():
        raise DomainError(409, "Released copy has a sealed repair record")
    return slate
