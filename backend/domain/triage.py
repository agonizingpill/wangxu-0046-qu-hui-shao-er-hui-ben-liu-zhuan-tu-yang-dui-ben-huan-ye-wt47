"""Loan-desk misbinding triage.

Workflow encoded here:

* The returned faulty copy (``anchor``) is the known error exemplar of one
  printing (``edition``).  Every same-printing signed copy carries 签收采点
  (sign-off shape captures) at its expected assembly positions.
* Each copy's deviation signature is the per-position weighted Hamming
  distance between its sign-off capture and the atlas pattern that *should*
  have been assembled there.  Candidates are ranked by how closely their
  deviation-position pattern resembles the anchor's error pattern.
* A shift (班) has a fixed quota (默认两本).  Claims are idempotent on the
  client request key / station; the shift row is locked so two posts racing
  for the same shift never over-allocate or hand out the same copy.
* Every dismantled book is back-filled with ``correct``/``wrong``; verdicted
  copies become 已验册 and are skipped afterwards, and the same-shift verdict
  evidence re-weights the remaining candidates.
* The original sign-off records and already-claimed copies are never mutated.
"""
from datetime import datetime
from uuid import uuid4

import numpy as np
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.bit_weights import as_array, corpus, learn

# A sign-off point whose learned weighted distance to the expected atlas leaf
# exceeds this is treated as a deviating assembly position.  A raw mismatch of
# >= 3 bits is also treated as a deviation even when the learned weights are
# small (some bit positions carry little discrimination weight).
DEVIATE_DISTANCE = 0.06
DEVIATE_RAW_BITS = 3

# Evidence weights from same-shift dismantling verdicts.  A confirmed wrong
# copy strengthens candidates with the same deviation signature; a verified
# correct copy weakens the signature it exhibited.
WRONG_EVIDENCE_WEIGHT = 0.30
CORRECT_EVIDENCE_WEIGHT = 0.45

# Minimum anchor similarity for a copy to be reported as a suspected same-pattern
# impact on a borrowing route.
ROUTE_SUSPECT_SIMILARITY = 0.55

AUTO_KEY_PREFIX = "auto:"
STATION_KEY_PREFIX = "station:"


# --------------------------------------------------------------------------- #
# Serialization helpers
# --------------------------------------------------------------------------- #

def iso(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _plain(row):
    if row is None:
        return None
    out = {}
    for key, value in dict(row).items():
        if isinstance(value, datetime):
            out[key] = value.isoformat()
        elif hasattr(value, "as_tuple"):  # Decimal
            out[key] = float(value)
        else:
            out[key] = value
    return out


def format_positions(positions):
    positions = sorted(int(p) for p in positions)
    if not positions:
        return "无"
    return "、".join(str(p) for p in positions)


# --------------------------------------------------------------------------- #
# Sign-off deviation signatures
# --------------------------------------------------------------------------- #

def learned_weights(conn, edition):
    """Learned normalized bit weights, falling back to uniform weights."""
    try:
        _templates, weights = learn(corpus(conn, edition))
        return weights
    except DomainError:
        return np.full(24, 1.0 / 24.0)


def atlas_masters(conn, edition):
    return {
        row["leaf_no"]: row["shape_bits"]
        for row in conn.execute(
            "SELECT leaf_no, shape_bits FROM atlas_leaves WHERE edition=%s", (edition,)
        ).fetchall()
    }


def _point_entry(bits, leaf_no, weights, masters):
    observed = as_array(bits)
    expected_bits = masters.get(leaf_no)
    if expected_bits is not None:
        expected = as_array(expected_bits)
        distance = float(np.dot(weights, np.abs(observed - expected)))
        raw_hamming = int(np.count_nonzero(observed != expected))
    else:
        distance = float(np.mean(np.abs(observed)))
        raw_hamming = None
    deviates = distance >= DEVIATE_DISTANCE or (
        raw_hamming is not None and raw_hamming >= DEVIATE_RAW_BITS
    )
    return {
        "bits": bits,
        "distance": round(distance, 6),
        "raw_hamming": raw_hamming,
        "deviates": bool(deviates),
    }


def signature(conn, copy_code, weights, masters):
    """Per-expected-position deviation signature of a signed copy."""
    rows = conn.execute(
        """
        SELECT leaf_no, shape_bits FROM signoff_points
        WHERE copy_code=%s ORDER BY leaf_no
        """,
        (copy_code,),
    ).fetchall()
    sig = {
        row["leaf_no"]: _point_entry(row["shape_bits"], row["leaf_no"], weights, masters)
        for row in rows
    }
    if sig:
        return sig
    # Compatibility with the repair/release capture trail (leaf_samples): a
    # signed-and-released copy may only have its comparison captures there.
    rows = conn.execute(
        """
        SELECT r.leaf_no AS leaf_no, s.shape_bits AS shape_bits
        FROM leaf_samples s
        JOIN repair_cases r ON r.code = s.repair
        WHERE r.copy_code=%s
        ORDER BY s.id DESC
        """,
        (copy_code,),
    ).fetchall()
    seen = set()
    for row in rows:
        if row["leaf_no"] in seen:
            continue
        seen.add(row["leaf_no"])
        sig[row["leaf_no"]] = _point_entry(row["shape_bits"], row["leaf_no"], weights, masters)
    return sig


def signature_similarity(sig_a, sig_b, weights):
    """Similarity of two deviation signatures, with explainable components.

    ``sig_a`` is conventionally the anchor/error exemplar and ``sig_b`` the
    candidate, though every component is symmetric.
    """
    positions = sorted(set(sig_a) & set(sig_b))
    if not positions:
        return 0.0, {
            "position_jaccard": 0.0, "distance_cosine": 0.0,
            "capture_bit_similarity": 0.0, "matched_positions": [],
            "anchor_positions": [], "candidate_positions": [],
        }
    flags_a = {p for p in positions if sig_a[p]["deviates"]}
    flags_b = {p for p in positions if sig_b[p]["deviates"]}
    union = flags_a | flags_b
    jaccard = len(flags_a & flags_b) / len(union) if union else 1.0

    dist_a = np.array([sig_a[p]["distance"] for p in positions], dtype=float)
    dist_b = np.array([sig_b[p]["distance"] for p in positions], dtype=float)
    norm_a, norm_b = float(np.linalg.norm(dist_a)), float(np.linalg.norm(dist_b))
    if norm_a > 1e-9 and norm_b > 1e-9:
        cosine = float(np.dot(dist_a, dist_b) / (norm_a * norm_b))
    elif np.allclose(dist_a, dist_b):
        cosine = 1.0
    else:
        cosine = 0.0
    cosine = max(0.0, min(1.0, cosine))

    # Compare the captured wrong patterns only at positions where at least one
    # side deviates from the expected atlas page; identical clean pages in a
    # same-printing run must not inflate error-pattern similarity.
    compared = sorted(union) if union else positions
    bit_parts = [
        1.0 - float(np.dot(
            weights,
            np.abs(as_array(sig_a[p]["bits"]) - as_array(sig_b[p]["bits"])),
        ))
        for p in compared
    ]
    bit_similarity = max(0.0, min(1.0, float(np.mean(bit_parts))))

    similarity = 0.40 * jaccard + 0.30 * cosine + 0.30 * bit_similarity
    return max(0.0, min(1.0, similarity)), {
        "position_jaccard": round(jaccard, 6),
        "distance_cosine": round(cosine, 6),
        "capture_bit_similarity": round(bit_similarity, 6),
        "matched_positions": sorted(flags_a & flags_b),
        "anchor_positions": sorted(flags_a),
        "candidate_positions": sorted(flags_b),
    }


# --------------------------------------------------------------------------- #
# Shifts
# --------------------------------------------------------------------------- #

def get_shift(conn, code, lock=False):
    query = "SELECT * FROM inspection_shifts WHERE code=%s"
    if lock:
        query += " FOR UPDATE"
    row = conn.execute(query, (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Inspection shift not found")
    return row


def resolve_anchor_copy(conn, anchor_copy=None, anchor_repair=None):
    copy_code = anchor_copy
    if anchor_repair:
        repair = conn.execute(
            "SELECT copy_code FROM repair_cases WHERE code=%s", (anchor_repair,)
        ).fetchone()
        if repair is None:
            raise DomainError(404, "Binding repair case not found")
        if copy_code and copy_code != repair["copy_code"]:
            raise DomainError(409, "Anchor copy and anchor repair case disagree")
        copy_code = repair["copy_code"]
    if not copy_code:
        raise DomainError(422, "anchor_copy (or anchor_repair) is required")
    copy = conn.execute(
        "SELECT code, edition, lending_route FROM circulating_copies WHERE code=%s", (copy_code,)
    ).fetchone()
    if copy is None:
        raise DomainError(404, "Returned faulty copy not found")
    return copy


def create_shift(conn, body, actor):
    anchor = resolve_anchor_copy(conn, body.anchor_copy, body.anchor_repair)
    edition = body.edition or anchor["edition"]
    if body.edition and body.edition != anchor["edition"]:
        raise DomainError(409, "Shift edition must match the returned copy's printing")
    code = body.code or f"SHIFT-{uuid4().hex[:10].upper()}"
    if conn.execute("SELECT 1 FROM inspection_shifts WHERE code=%s", (code,)).fetchone():
        raise DomainError(409, "Inspection shift code already exists")
    row = conn.execute(
        """
        INSERT INTO inspection_shifts(code,title,edition,anchor_copy,anchor_repair,quota,created_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """,
        (code, body.title or f"错页同类拆验班 {code}", edition, anchor["code"],
         body.anchor_repair, body.quota, actor),
    ).fetchone()
    return _plain(row)


def ensure_shift_for_anchor(conn, body, actor):
    if body.shift_code:
        return get_shift(conn, body.shift_code)
    anchor = resolve_anchor_copy(conn, body.anchor_copy, body.anchor_repair)
    existing = conn.execute(
        """
        SELECT * FROM inspection_shifts
        WHERE anchor_copy=%s AND status='open'
        ORDER BY created_at DESC LIMIT 1
        """,
        (anchor["code"],),
    ).fetchone()
    if existing is not None:
        return existing
    code = f"SHIFT-{uuid4().hex[:10].upper()}"
    quota = body.quota or 2
    row = conn.execute(
        """
        INSERT INTO inspection_shifts(code,title,edition,anchor_copy,anchor_repair,quota,created_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """,
        (code, body.title or f"错页同类拆验班 {code}", anchor["edition"], anchor["code"],
         body.anchor_repair, quota, actor),
    ).fetchone()
    return row


def list_shifts(conn):
    rows = conn.execute(
        """
        SELECT s.*,
               (SELECT count(*) FROM inspection_claims c WHERE c.shift_code=s.code) AS claimed_count,
               (SELECT count(*) FROM inspection_verdicts v WHERE v.shift_code=s.code) AS verdict_count
        FROM inspection_shifts s ORDER BY s.created_at DESC, s.code DESC
        """
    ).fetchall()
    return [_plain(r) for r in rows]


# --------------------------------------------------------------------------- #
# Ranking
# --------------------------------------------------------------------------- #

def _verdict_map(conn):
    return {
        row["copy_code"]: _plain(row)
        for row in conn.execute("SELECT * FROM inspection_verdicts").fetchall()
    }


def build_ranking(conn, shift):
    """Rank every same-edition copy against the shift's returned anchor."""
    edition = shift["edition"]
    anchor_code = shift["anchor_copy"]
    weights = learned_weights(conn, edition)
    masters = atlas_masters(conn, edition)

    anchor_sig = signature(conn, anchor_code, weights, masters)
    anchor_flags = [p for p, entry in anchor_sig.items() if entry["deviates"]]

    shift_verdicts = conn.execute(
        """
        SELECT v.id, v.result, v.copy_code, v.claim_id, v.recorded_at
        FROM inspection_verdicts v
        JOIN inspection_claims c ON c.id = v.claim_id
        WHERE c.shift_code=%s ORDER BY v.id
        """,
        (shift["code"],),
    ).fetchall()
    verdict_sigs = {
        row["copy_code"]: signature(conn, row["copy_code"], weights, masters)
        for row in shift_verdicts
    }
    inspected = {
        row["copy_code"]
        for row in conn.execute("SELECT copy_code FROM inspection_verdicts").fetchall()
    }
    claimed_in_shift = {
        row["copy_code"]
        for row in conn.execute(
            "SELECT copy_code FROM inspection_claims WHERE shift_code=%s", (shift["code"],)
        ).fetchall()
    }
    all_copies = conn.execute(
        "SELECT code, edition, lending_route FROM circulating_copies WHERE edition=%s ORDER BY code",
        (edition,),
    ).fetchall()

    rankings = []
    for copy in all_copies:
        code = copy["code"]
        sig = signature(conn, code, weights, masters)
        similarity, components = signature_similarity(anchor_sig, sig, weights)

        evidence = []
        adjustment = 0.0
        for verdict in shift_verdicts:
            other_sig = verdict_sigs[verdict["copy_code"]]
            other_sim, _ = signature_similarity(sig, other_sig, weights)
            weight = WRONG_EVIDENCE_WEIGHT if verdict["result"] == "wrong" else CORRECT_EVIDENCE_WEIGHT
            contribution = weight * other_sim
            if verdict["result"] == "correct":
                contribution = -contribution
            adjustment += contribution
            evidence.append({
                "claim_id": verdict["claim_id"],
                "copy_code": verdict["copy_code"],
                "result": verdict["result"],
                "signature_similarity": round(other_sim, 6),
                "contribution": round(contribution, 6),
                "recorded_at": iso(verdict["recorded_at"]),
            })

        rank_score = similarity + adjustment
        candidate_flags = components["candidate_positions"]
        matched = components["matched_positions"]
        if matched:
            match_text = f"第{format_positions(matched)}页"
        elif anchor_flags and candidate_flags:
            match_text = "无重合偏离位置"
        elif not anchor_flags:
            match_text = "锚点无显著偏离位置"
        else:
            match_text = "候选无显著偏离位置"
        evidence_text = ""
        if abs(adjustment) > 1e-9:
            parts = [f"{e['copy_code']}判定{e['result']}({e['contribution']:+.2f})" for e in evidence]
            evidence_text = f"；班内回填证据加权调整 {adjustment:+.2f}［{'; '.join(parts)}］"
        summary = (
            f"该册签收采点相对应装图样的偏离位置为第{format_positions(candidate_flags)}页，"
            f"与退回错册 {anchor_code} 的偏离位置（第{format_positions(anchor_flags)}页）"
            f"重合 {len(matched)} 处（{match_text}）；位置重合度 {components['position_jaccard']:.2f}、"
            f"偏离向量余弦 {components['distance_cosine']:.2f}、采点图样相似度 "
            f"{components['capture_bit_similarity']:.2f}，锚点相似分 {similarity:.2f}，"
            f"综合选册分 {rank_score:.2f}{evidence_text}。"
        )
        reason = {
            "summary": summary,
            "basis": "signoff_deviation_positions_vs_expected_atlas",
            "anchor_copy": anchor_code,
            "anchor_deviation_positions": anchor_flags,
            "candidate_deviation_positions": candidate_flags,
            "matched_positions": matched,
            "position_jaccard": components["position_jaccard"],
            "distance_cosine": components["distance_cosine"],
            "capture_bit_similarity": components["capture_bit_similarity"],
            "anchor_similarity": round(similarity, 6),
            "evidence_adjustment": round(adjustment, 6),
            "rank_score": round(rank_score, 6),
            "evidence": evidence,
            "selection_rule": (
                "候选限定同印次；跳过退回错册、已有回填的已验册与本班已领册；"
                "按偏离位置模式与锚点错例的相似度降序，班内对错回填证据实时加权。"
            ),
        }
        if code == anchor_code:
            state = "returned_anchor"
        elif code in inspected:
            state = "inspected"
        elif code in claimed_in_shift:
            state = "claimed"
        else:
            state = "candidate"
        rankings.append({
            "copy_code": code,
            "edition": copy["edition"],
            "lending_route": copy["lending_route"],
            "state": state,
            "score": round(float(rank_score), 6),
            "anchor_similarity": round(float(similarity), 6),
            "evidence_adjustment": round(float(adjustment), 6),
            "deviation_positions": candidate_flags,
            "anchor_deviation_positions": anchor_flags,
            "matched_positions": matched,
            "components": components,
            "evidence": evidence,
            "has_signoff_points": bool(sig),
            "reason": reason,
            "reason_text": summary,
        })

    rankings.sort(key=lambda item: (-item["score"], -item["anchor_similarity"], item["copy_code"]))
    for index, item in enumerate(rankings, start=1):
        item["rank"] = index

    claimable = [item for item in rankings if item["state"] == "candidate"]
    return {
        "shift": _plain(shift),
        "anchor_copy": anchor_code,
        "edition": edition,
        "anchor_deviation_positions": anchor_flags,
        "rankings": rankings,
        "claimable": claimable,
        "skipped": {
            "returned_anchor": [anchor_code],
            "inspected": sorted(inspected & {c["code"] for c in all_copies}),
            "claimed_in_shift": sorted(claimed_in_shift),
        },
    }


def shift_detail(conn, code):
    shift = get_shift(conn, code)
    ranking = build_ranking(conn, shift)
    claims = conn.execute(
        "SELECT * FROM inspection_claims WHERE shift_code=%s ORDER BY id", (code,)
    ).fetchall()
    verdict_map = _verdict_map(conn)
    claim_payloads = []
    for claim in claims:
        claim_payloads.append(claim_payload(conn, claim, replay=False, verdict=verdict_map.get(claim["copy_code"])))
    return {
        "shift": _plain(shift),
        "claimed_count": len(claims),
        "remaining": max(0, shift["quota"] - len(claims)),
        "claims": claim_payloads,
        "ranking": ranking["rankings"],
        "skipped": ranking["skipped"],
        "anchor_deviation_positions": ranking["anchor_deviation_positions"],
    }


# --------------------------------------------------------------------------- #
# Claims (领册) with idempotency and quota
# --------------------------------------------------------------------------- #

def extract_identity(body, headers=None):
    headers = headers or {}
    header_key = headers.get("idempotency-key") or headers.get("x-idempotency-key")
    header_station = (
        headers.get("x-station") or headers.get("x-post") or headers.get("x-desk")
        or headers.get("x-workstation")
    )
    key = (header_key or body.idempotency_key or "").strip() or None
    station = (header_station or body.station or "").strip() or None
    return key, station


def claim_payload(conn, claim, replay, verdict=None):
    claim = _plain(claim)
    copy = conn.execute(
        "SELECT code, edition, lending_route FROM circulating_copies WHERE code=%s",
        (claim["copy_code"],),
    ).fetchone()
    shift = conn.execute(
        "SELECT code, quota, status FROM inspection_shifts WHERE code=%s", (claim["shift_code"],)
    ).fetchone()
    if verdict is None:
        verdict = conn.execute(
            "SELECT * FROM inspection_verdicts WHERE claim_id=%s", (claim["id"],)
        ).fetchone()
        verdict = _plain(verdict) if verdict else None
    claimed_count = conn.execute(
        "SELECT count(*) AS n FROM inspection_claims WHERE shift_code=%s", (claim["shift_code"],)
    ).fetchone()["n"]
    reason_obj = claim.get("reason") or {}
    return {
        "claim_id": claim["id"],
        "id": claim["id"],
        "shift_code": claim["shift_code"],
        "copy_code": claim["copy_code"],
        "book_code": claim["copy_code"],
        "copy": _plain(copy) if copy else None,
        "selected_copy": _plain(copy) if copy else None,
        "station": claim["station"],
        "idempotency_key": claim["request_key"],
        "request_key": claim["request_key"],
        "rank_no": claim["rank_no"],
        "score": claim["score"],
        "reason": reason_obj.get("summary", "") if isinstance(reason_obj, dict) else str(reason_obj),
        "reason_text": reason_obj.get("summary", "") if isinstance(reason_obj, dict) else str(reason_obj),
        "reason_detail": reason_obj if isinstance(reason_obj, dict) else {},
        "matched_positions": reason_obj.get("matched_positions", []) if isinstance(reason_obj, dict) else [],
        "idempotent_replay": bool(replay),
        "replayed": bool(replay),
        "quota": shift["quota"] if shift else None,
        "shift_status": shift["status"] if shift else None,
        "claimed_count": claimed_count,
        "remaining": max(0, (shift["quota"] if shift else 0) - claimed_count),
        "claimed_by": claim["claimed_by"],
        "claimed_at": claim["claimed_at"],
        "verdict": verdict,
    }


def claim_next(conn, code, body, actor, headers=None):
    # Lock the shift row first: concurrent posts serialize here, so the quota
    # and the candidate pool cannot race.
    shift = get_shift(conn, code, lock=True)
    if shift["status"] != "open":
        raise DomainError(409, "本班已结束，不能继续领册")

    key, station = extract_identity(body, headers)
    stored_key = key or (f"{STATION_KEY_PREFIX}{station}" if station else f"{AUTO_KEY_PREFIX}{uuid4().hex}")

    existing = conn.execute(
        "SELECT * FROM inspection_claims WHERE shift_code=%s AND request_key=%s",
        (code, stored_key),
    ).fetchone()
    if existing is not None:
        return claim_payload(conn, existing, replay=True)

    # A post (岗) is also a stable retry identity: if this station already
    # holds a claim in the shift, a repeated submission from the same post
    #领回原册 instead of occupying another slot.
    if station:
        station_claim = conn.execute(
            "SELECT * FROM inspection_claims WHERE shift_code=%s AND station=%s ORDER BY id LIMIT 1",
            (code, station),
        ).fetchone()
        if station_claim is not None:
            return claim_payload(conn, station_claim, replay=True)

    claimed_count = conn.execute(
        "SELECT count(*) AS n FROM inspection_claims WHERE shift_code=%s", (code,)
    ).fetchone()["n"]
    if claimed_count >= shift["quota"]:
        raise DomainError(
            409,
            f"本班每班共 {shift['quota']} 本，名额已用完；重试请携带原领册的幂等键/岗标识以领回原册",
        )

    ranking = build_ranking(conn, shift)
    candidates = ranking["claimable"]
    if not candidates:
        raise DomainError(409, "没有可拆验的同印次册子：退回错册与已验册均已跳过，本班已领册也已占完候选")
    pick = candidates[0]
    reason_obj = pick["reason"]
    evidence_snapshot = {
        "anchor_copy": ranking["anchor_copy"],
        "anchor_deviation_positions": ranking["anchor_deviation_positions"],
        "anchor_similarity": pick["anchor_similarity"],
        "score": pick["score"],
        "rank": pick["rank"],
        "candidates_considered": len(ranking["rankings"]),
        "claimable_at_claim": len(candidates),
        "same_shift_evidence": pick["evidence"],
    }

    try:
        with conn.transaction():
            claim = conn.execute(
                """
                INSERT INTO inspection_claims
                    (shift_code, copy_code, station, request_key, rank_no, score, reason,
                     evidence_snapshot, claimed_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (code, pick["copy_code"], station or "unspecified", stored_key,
                 claimed_count + 1, pick["score"], Jsonb(reason_obj),
                 Jsonb(evidence_snapshot), actor),
            ).fetchone()
    except UniqueViolation:
        # Concurrent duplicate of the same key (or the same copy won by another
        # post): return the original claim for a keyed retry, otherwise fail
        # loudly so the client can re-request and receive the next available.
        raced = conn.execute(
            "SELECT * FROM inspection_claims WHERE shift_code=%s AND request_key=%s",
            (code, stored_key),
        ).fetchone()
        if raced is not None:
            return claim_payload(conn, raced, replay=True)
        raise DomainError(409, "该册刚被另一岗领走，请重新提交领册") from None

    return claim_payload(conn, claim, replay=False)


def claim_top_level(conn, body, actor, headers=None):
    """Standalone 领册 entry (``POST /inspection-claims`` and aliases).

    Without an explicit ``shift_code`` the request opens a fresh shift for the
    returned anchor (quota defaults to two).  An explicit idempotency key is
    resolved globally first, so a retry reaching any alias path returns the
    original claim instead of opening another shift.
    """
    key, _station = extract_identity(body, headers)
    if key:
        global_claim = conn.execute(
            "SELECT * FROM inspection_claims WHERE request_key=%s ORDER BY id DESC LIMIT 1",
            (key,),
        ).fetchone()
        if global_claim is not None:
            return claim_payload(conn, global_claim, replay=True)

    if body.shift_code:
        return claim_next(conn, body.shift_code, body, actor, headers)

    anchor = resolve_anchor_copy(conn, body.anchor_copy, body.anchor_repair)
    code = f"SHIFT-{uuid4().hex[:10].upper()}"
    shift = conn.execute(
        """
        INSERT INTO inspection_shifts(code,title,edition,anchor_copy,anchor_repair,quota,created_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """,
        (code, body.title or f"错页同类拆验班 {code}", anchor["edition"], anchor["code"],
         body.anchor_repair, body.quota or 2, actor),
    ).fetchone()
    return claim_next(conn, shift["code"], body, actor, headers)


# --------------------------------------------------------------------------- #
# Verdicts (回填对错)
# --------------------------------------------------------------------------- #

def record_verdict(conn, claim_id, body, actor):
    try:
        result = body.normalized_result()
    except ValueError as exc:
        raise DomainError(422, str(exc)) from None

    claim = conn.execute(
        "SELECT * FROM inspection_claims WHERE id=%s FOR UPDATE", (claim_id,)
    ).fetchone()
    if claim is None:
        raise DomainError(404, "Inspection claim not found")

    existing = conn.execute(
        "SELECT * FROM inspection_verdicts WHERE claim_id=%s", (claim_id,)
    ).fetchone()
    if existing is not None:
        return {
            "verdict": _plain(existing),
            "already_recorded": True,
            "claim": claim_payload(conn, claim, replay=False, verdict=_plain(existing)),
        }

    verdict = conn.execute(
        """
        INSERT INTO inspection_verdicts
            (claim_id, shift_code, copy_code, result, found_leaf_no, detail, recorded_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING *
        """,
        (claim["id"], claim["shift_code"], claim["copy_code"], result,
         body.found_leaf_no, body.detail, actor),
    ).fetchone()
    shift = get_shift(conn, claim["shift_code"])
    claimed_count = conn.execute(
        "SELECT count(*) AS n FROM inspection_claims WHERE shift_code=%s", (shift["code"],)
    ).fetchone()["n"]
    verdict_count = conn.execute(
        "SELECT count(*) AS n FROM inspection_verdicts WHERE shift_code=%s", (shift["code"],)
    ).fetchone()["n"]
    return {
        "verdict": _plain(verdict),
        "already_recorded": False,
        "claim": claim_payload(conn, claim, replay=False, verdict=_plain(verdict)),
        "shift_progress": {
            "shift_code": shift["code"],
            "quota": shift["quota"],
            "claimed_count": claimed_count,
            "verdict_count": verdict_count,
            "remaining_slots": max(0, shift["quota"] - claimed_count),
        },
        "next_ranking_top": build_ranking(conn, shift)["claimable"][:3],
    }


# --------------------------------------------------------------------------- #
# Route impact (错页波及哪些借阅路线)
# --------------------------------------------------------------------------- #

def route_impact(conn, shift_code):
    shift = get_shift(conn, shift_code)
    ranking = build_ranking(conn, shift)
    verdict_map = _verdict_map(conn)

    routes = {}
    for item in ranking["rankings"]:
        code = item["copy_code"]
        verdict = verdict_map.get(code)
        if code == shift["anchor_copy"]:
            status = "returned_anchor"
        elif verdict and verdict["result"] == "wrong":
            status = "confirmed_wrong"
        elif verdict and verdict["result"] == "correct":
            status = "inspected_correct"
        elif item["state"] == "claimed":
            status = "claimed_pending_verdict"
        elif item["matched_positions"] or item["anchor_similarity"] >= ROUTE_SUSPECT_SIMILARITY:
            status = "suspected_same_pattern"
        else:
            status = "unrelated"

        route = item["lending_route"] or "未分配路线"
        bucket = routes.setdefault(route, {
            "lending_route": route,
            "edition": item["edition"],
            "copies_total": 0,
            "affected_copies": [],
            "affected_positions": set(),
            "confirmed_wrong": 0,
            "suspected": 0,
            "returned_anchor": 0,
        })
        bucket["copies_total"] += 1
        if status == "confirmed_wrong":
            bucket["confirmed_wrong"] += 1
        elif status == "suspected_same_pattern":
            bucket["suspected"] += 1
        elif status == "returned_anchor":
            bucket["returned_anchor"] += 1

        is_affected = status in {
            "returned_anchor", "confirmed_wrong", "suspected_same_pattern",
            "claimed_pending_verdict",
        }
        if is_affected:
            bucket["affected_positions"].update(item["matched_positions"] or item["deviation_positions"])
            bucket["affected_copies"].append({
                "copy_code": code,
                "status": status,
                "score": item["score"],
                "anchor_similarity": item["anchor_similarity"],
                "matched_positions": item["matched_positions"],
                "deviation_positions": item["deviation_positions"],
                "verdict": (
                    {"result": verdict["result"], "detail": verdict.get("detail", ""),
                     "found_leaf_no": verdict.get("found_leaf_no")}
                    if verdict else None
                ),
            })

    route_list = []
    for bucket in routes.values():
        positions = sorted(bucket.pop("affected_positions"))
        bucket["affected_leaf_positions"] = positions
        bucket["affected_copies"].sort(key=lambda c: (-c["anchor_similarity"], c["copy_code"]))
        bucket["affected_copy_count"] = len(bucket["affected_copies"])
        route_list.append(bucket)
    route_list.sort(
        key=lambda r: (-(r["confirmed_wrong"] + r["returned_anchor"] + r["suspected"]), r["lending_route"])
    )

    affected_copies = [c for r in route_list for c in r["affected_copies"]]
    all_positions = sorted({p for r in route_list for p in r["affected_leaf_positions"]})
    return {
        "shift_code": shift["code"],
        "edition": shift["edition"],
        "anchor_copy": shift["anchor_copy"],
        "anchor_deviation_positions": ranking["anchor_deviation_positions"],
        "suspect_similarity_threshold": ROUTE_SUSPECT_SIMILARITY,
        "routes": route_list,
        "summary": {
            "routes_total": len(route_list),
            "routes_affected": sum(1 for r in route_list if r["affected_copy_count"] > 0),
            "copies_affected": len(affected_copies),
            "confirmed_wrong": sum(r["confirmed_wrong"] for r in route_list),
            "suspected_same_pattern": sum(r["suspected"] for r in route_list),
            "affected_leaf_positions": all_positions,
        },
    }


def latest_shift_code(conn):
    row = conn.execute(
        "SELECT code FROM inspection_shifts ORDER BY created_at DESC, code DESC LIMIT 1"
    ).fetchone()
    return row["code"] if row else None


# --------------------------------------------------------------------------- #
# Sign-off ingestion (签收照 / 采点录入，供建档与复验使用)
# --------------------------------------------------------------------------- #

def add_signoff(conn, body, actor):
    copy = conn.execute(
        "SELECT code FROM circulating_copies WHERE code=%s", (body.copy_code,)
    ).fetchone()
    if copy is None:
        raise DomainError(404, "Circulating picture-book copy not found")
    signer = body.signed_by or actor
    if conn.execute("SELECT 1 FROM users WHERE username=%s AND active", (signer,)).fetchone() is None:
        raise DomainError(400, "Sign-off actor must be an active user")
    ref = body.signoff_ref or f"SIG-{body.copy_code}"
    signed_at = None
    if body.signed_at:
        try:
            signed_at = datetime.fromisoformat(body.signed_at.replace("Z", "+00:00"))
        except ValueError:
            raise DomainError(422, "signed_at must be ISO-8601") from None
    try:
        row = conn.execute(
            """
            INSERT INTO copy_signoffs(copy_code, signoff_ref, signed_by, signed_at, note)
            VALUES (%s, %s, %s, COALESCE(%s, now()), %s) RETURNING *
            """,
            (body.copy_code, ref, signer, signed_at, body.note),
        ).fetchone()
        return {"signoff": _plain(row), "created": True}
    except UniqueViolation:
        existing = conn.execute(
            "SELECT * FROM copy_signoffs WHERE copy_code=%s OR signoff_ref=%s",
            (body.copy_code, ref),
        ).fetchone()
        return {"signoff": _plain(existing), "created": False, "note": "该册已有原签收记录，原样保留"}


def _ensure_signoff(conn, copy_code, actor):
    row = conn.execute("SELECT * FROM copy_signoffs WHERE copy_code=%s", (copy_code,)).fetchone()
    if row is not None:
        return row
    ref = f"SIG-{copy_code}"
    return conn.execute(
        """
        INSERT INTO copy_signoffs(copy_code, signoff_ref, signed_by)
        VALUES (%s, %s, %s) RETURNING *
        """,
        (copy_code, ref, actor),
    ).fetchone()


def add_point(conn, body, actor):
    copy = conn.execute(
        "SELECT code FROM circulating_copies WHERE code=%s", (body.copy_code,)
    ).fetchone()
    if copy is None:
        raise DomainError(404, "Circulating picture-book copy not found")
    signoff = _ensure_signoff(conn, body.copy_code, actor)
    try:
        row = conn.execute(
            """
            INSERT INTO signoff_points(signoff_id, copy_code, leaf_no, shape_bits)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (copy_code, leaf_no) DO NOTHING
            RETURNING *
            """,
            (signoff["id"], body.copy_code, body.leaf_no, body.shape_bits),
        ).fetchone()
    except UniqueViolation:
        row = None
    if row is None:
        existing = conn.execute(
            "SELECT * FROM signoff_points WHERE copy_code=%s AND leaf_no=%s",
            (body.copy_code, body.leaf_no),
        ).fetchone()
        return {"point": _plain(existing), "created": False, "note": "原签收采点已存在，未改写"}
    return {"point": _plain(row), "created": True}


def add_points_bulk(conn, body, actor):
    results = [add_point(conn, point, actor) for point in body.points]
    return {"received": len(results), "points": results}


def add_copy(conn, body):
    edition = conn.execute(
        "SELECT code FROM picture_editions WHERE code=%s", (body.edition,)
    ).fetchone()
    if edition is None:
        raise DomainError(404, "Picture-book printing not found")
    try:
        row = conn.execute(
            """
            INSERT INTO circulating_copies(code, edition, lending_route)
            VALUES (%s, %s, %s) RETURNING *
            """,
            (body.code, body.edition, body.lending_route),
        ).fetchone()
    except UniqueViolation:
        raise DomainError(409, "Circulating copy code already exists") from None
    return _plain(row)


def copies_overview(conn, edition=None):
    query = """
        SELECT c.code, c.edition, c.lending_route,
               (SELECT count(*) FROM signoff_points p WHERE p.copy_code=c.code) AS point_count,
               (SELECT v.result FROM inspection_verdicts v WHERE v.copy_code=c.code
                ORDER BY v.id DESC LIMIT 1) AS latest_verdict,
               (SELECT count(*) FROM inspection_claims cl WHERE cl.copy_code=c.code) AS claim_count
        FROM circulating_copies c
    """
    params = ()
    if edition:
        query += " WHERE c.edition=%s"
        params = (edition,)
    query += " ORDER BY c.edition, c.code LIMIT 500"
    return [_plain(row) for row in conn.execute(query, params).fetchall()]
