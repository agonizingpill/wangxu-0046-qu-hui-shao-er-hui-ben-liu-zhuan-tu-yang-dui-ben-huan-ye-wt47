"""Rank synthetic atlas shapes for the current printing and capture identity."""
from core.jobs import enqueue
from domain.bit_weights import corpus
from domain.leaf_capture import sample
from domain.repair_register import editable
from domain.shape_similarity import match


def submit(conn, code, sample_id):
    editable(conn, code)
    sample(conn, code, sample_id)
    return enqueue(conn, "match_picture_folio", {"repair": code, "sample": sample_id})


def analyze(conn, code, sample_id):
    record = editable(conn, code)
    observed = sample(conn, code, sample_id)
    fit = match(corpus(conn, record["edition"]), observed["shape_bits"])
    return {"repair": code, "sample": sample_id, "printing": record["edition"], **fit}
