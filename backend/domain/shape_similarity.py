"""Compare folio shape fingerprints in recorded and 180-degree orientations."""
import numpy as np

from domain.bit_weights import as_array, digest, learn


def match(rows, scan):
    prototypes, weights = learn(rows)
    query = as_array(scan)
    ordered = []
    for number, template in prototypes.items():
        for degrees, shape in ((0, query), (180, query[::-1])):
            gap = float(np.dot(weights, np.abs(template - shape)))
            ordered.append({"leaf_no": number, "rotation": degrees, "distance": round(gap, 6)})
    ordered.sort(key=lambda row: (row["distance"], row["leaf_no"], row["rotation"]))
    separation = ordered[1]["distance"] - ordered[0]["distance"]
    return {"method": "learned_weighted_hamming", "atlas_sha256": digest(rows),
            "weights": weights.round(7).tolist(), "nearest": ordered[:6], "margin": round(separation, 6),
            "clear_match": ordered[0]["distance"] <= .16 and separation >= .06}
