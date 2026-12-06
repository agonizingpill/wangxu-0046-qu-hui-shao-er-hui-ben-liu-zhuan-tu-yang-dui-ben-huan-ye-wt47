"""Learn bit discrimination and repeatability from the current printing's atlas."""
from collections import defaultdict
from hashlib import sha256
import json

import numpy as np

from core.errors import DomainError


def as_array(bits):
    return np.fromiter((int(bit) for bit in bits), dtype=float, count=24)


def corpus(conn, edition):
    return conn.execute(
        """
        SELECT a.leaf_no,a.shape_bits AS master,r.sample_ref,r.shape_bits AS replicate
        FROM atlas_leaves a LEFT JOIN atlas_replicates r ON a.edition=r.edition AND a.leaf_no=r.leaf_no
        WHERE a.edition=%s ORDER BY a.leaf_no,r.sample_ref
        """, (edition,),
    ).fetchall()


def digest(rows):
    return sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def learn(rows):
    repeat = defaultdict(list)
    templates = {}
    for row in rows:
        templates[row["leaf_no"]] = as_array(row["master"])
        if row["replicate"] is not None:
            repeat[row["leaf_no"]].append(as_array(row["replicate"]))
    if len(templates) < 4 or any(len(repeat[leaf]) < 2 for leaf in templates):
        raise DomainError(409, "Atlas requires two aligned captures for each of at least four leaves")
    frequency = np.mean(list(templates.values()), axis=0)
    balance = 4 * frequency * (1 - frequency)
    stable = np.mean([1 - np.mean(np.abs(templates[leaf] - repeat[leaf]), axis=0) for leaf in templates], axis=0)
    weights = np.maximum(.08, balance * stable)
    return templates, weights / np.sum(weights)
