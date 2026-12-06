"""Dispatch learned weighted-Hamming folio matches."""
from core.errors import DomainError
from domain.matching_jobs import analyze


def run(conn, kind, payload):
    if kind != "match_picture_folio":
        raise DomainError(422, "Unknown folio matching task")
    return analyze(conn, payload["repair"], payload["sample"])
