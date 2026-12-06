"""Set up fictional lending copies and reproducible synthetic shapes for two printings."""
from random import Random

from psycopg.types.json import Jsonb


def changed(bits, index):
    return bits[:index] + str(1 - int(bits[index])) + bits[index + 1:]


def flip_indices(bits, indices):
    out = list(bits)
    for index in indices:
        out[index] = str(1 - int(out[index]))
    return "".join(out)


# --------------------------------------------------------------------------- #
# 借阅岗错页拆验演示数据
#
# 退回错册 WIND-BAG-04（WIND-P1，竹桥亲子阅读包）的签收采点在第 2、5 页偏离
# 第一印应装图样；同印次已签册中 WIND-BAG-11 / WIND-BAG-13 / WIND-BAG-17 带
# 完全相同的偏离图样（同类错例），WIND-BAG-12 只偏第 2 页，WIND-BAG-16 偏同一
# 两个位置但错位图样不同，WIND-BAG-15 偏在第 1、4 页（另一类错装），
# WIND-BAG-14 / WIND-BAG-18 只有不可靠位的单点噪声（近似干净）。
# WIND-BAG-17 / WIND-BAG-18 已在历史班拆验并回填，选册时跳过。
# --------------------------------------------------------------------------- #

TRIAGE_COPIES = [
    # code, edition, lending_route
    ("WIND-BAG-04", "WIND-P1", "竹桥亲子阅读包"),   # 退回的错册（锚点）
    ("WIND-BAG-11", "WIND-P1", "竹桥亲子阅读包"),   # 与锚点完全同类
    ("WIND-BAG-12", "WIND-P1", "竹桥亲子阅读包"),   # 仅第 2 页偏离
    ("WIND-BAG-13", "WIND-P1", "河畔故事漂流包"),   # 与锚点完全同类（跨路线）
    ("WIND-BAG-14", "WIND-P1", "河畔故事漂流包"),   # 近干净（低位噪声）
    ("WIND-BAG-15", "WIND-P1", "山径绘本借阅线"),   # 第 1、4 页另一类偏离
    ("WIND-BAG-16", "WIND-P1", "山径绘本借阅线"),   # 同位置不同错位图样
    ("WIND-BAG-17", "WIND-P1", "星光驿站借阅路线"),  # 已验：错（历史班）
    ("WIND-BAG-18", "WIND-P1", "星光驿站借阅路线"),  # 已验：对（历史班）
]

# 每页偏离图样相对第一印基准位的翻转位集合（确定性、可复现）
ERR_PAGE_2 = (3, 7, 15)
ERR_PAGE_5 = (1, 9, 20)
ALT_PAGE_2 = (0, 12, 23)
ALT_PAGE_5 = (4, 10, 17)
NOISE_PAGE_3 = (11,)
DIFF_PAGE_1 = (2, 8)
DIFF_PAGE_4 = (6, 14, 19)

TRIAGE_PLAN = {
    "WIND-BAG-04": {2: ERR_PAGE_2, 5: ERR_PAGE_5},
    "WIND-BAG-11": {2: ERR_PAGE_2, 5: ERR_PAGE_5},
    "WIND-BAG-13": {2: ERR_PAGE_2, 5: ERR_PAGE_5},
    "WIND-BAG-17": {2: ERR_PAGE_2, 5: ERR_PAGE_5},
    "WIND-BAG-12": {2: ERR_PAGE_2},
    "WIND-BAG-16": {2: ALT_PAGE_2, 5: ALT_PAGE_5},
    "WIND-BAG-14": {3: NOISE_PAGE_3},
    "WIND-BAG-18": {3: NOISE_PAGE_3},
    "WIND-BAG-15": {1: DIFF_PAGE_1, 4: DIFF_PAGE_4},
}


def seed_triage(conn, prototype):
    for code, edition, route in TRIAGE_COPIES:
        conn.execute(
            """
            INSERT INTO circulating_copies(code,edition,lending_route)
            VALUES (%s,%s,%s) ON CONFLICT(code) DO NOTHING
            """,
            (code, edition, route),
        )

    for code, plan in TRIAGE_PLAN.items():
        conn.execute(
            """
            INSERT INTO copy_signoffs(copy_code,signoff_ref,signed_by,note)
            VALUES (%s,%s,'operator','演示签收采点档案，原记录留档')
            ON CONFLICT(copy_code) DO NOTHING
            """,
            (code, f"SIG-{code}"),
        )
        for leaf_no in range(1, 7):
            base = prototype[leaf_no]
            flips = plan.get(leaf_no)
            bits = flip_indices(base, flips) if flips else base
            conn.execute(
                """
                INSERT INTO signoff_points(signoff_id,copy_code,leaf_no,shape_bits)
                SELECT s.id, %s, %s, %s
                FROM copy_signoffs s WHERE s.copy_code=%s
                ON CONFLICT (copy_code, leaf_no) DO NOTHING
                """,
                (code, leaf_no, bits, code),
            )

    # 历史班：两本已拆验册，回填一错一对（同时构成「已验册跳过」与历史证据）
    conn.execute(
        """
        INSERT INTO inspection_shifts
            (code,title,edition,anchor_copy,quota,status,created_by,closed_at)
        VALUES ('SHIFT-PRIOR-001','第一印错页首轮拆验（历史班）','WIND-P1','WIND-BAG-04',
                2,'closed','operator',now())
        ON CONFLICT(code) DO NOTHING
        """,
    )
    prior_claims = [
        ("SHIFT-PRIOR-001", "WIND-BAG-17", "desk-1", "SEED-KEY-PRIOR-17", 1,
         {"summary": "历史班首选：第2、5页偏离与退回错册一致，拆验确认错装。",
          "matched_positions": [2, 5], "result": "wrong"}),
        ("SHIFT-PRIOR-001", "WIND-BAG-18", "desk-2", "SEED-KEY-PRIOR-18", 2,
         {"summary": "历史班次选：仅第3页低位噪声，拆验确认装配正确。",
          "matched_positions": [], "result": "correct"}),
    ]
    for shift, copy, station, key, rank, reason in prior_claims:
        conn.execute(
            """
            INSERT INTO inspection_claims
                (shift_code,copy_code,station,request_key,rank_no,score,reason,
                 evidence_snapshot,claimed_by)
            VALUES (%s,%s,%s,%s,%s,0.9,%s,'{}'::jsonb,'operator')
            ON CONFLICT (shift_code, request_key) DO NOTHING
            """,
            (shift, copy, station, key, rank, Jsonb(reason)),
        )
    conn.execute(
        """
        INSERT INTO inspection_verdicts
            (claim_id,shift_code,copy_code,result,found_leaf_no,detail,recorded_by)
        SELECT c.id, c.shift_code, c.copy_code, 'wrong', 2,
               '拆页核对：第2页装入第二印近似图样，与锚点错例同位置。', 'operator'
        FROM inspection_claims c
        WHERE c.shift_code='SHIFT-PRIOR-001' AND c.request_key='SEED-KEY-PRIOR-17'
          AND NOT EXISTS (SELECT 1 FROM inspection_verdicts v WHERE v.claim_id=c.id)
        """,
    )
    conn.execute(
        """
        INSERT INTO inspection_verdicts
            (claim_id,shift_code,copy_code,result,found_leaf_no,detail,recorded_by)
        SELECT c.id, c.shift_code, c.copy_code, 'correct', NULL,
               '拆页核对：六页图样与第一印应装图样一致，单点噪声不影响装配。', 'operator'
        FROM inspection_claims c
        WHERE c.shift_code='SHIFT-PRIOR-001' AND c.request_key='SEED-KEY-PRIOR-18'
          AND NOT EXISTS (SELECT 1 FROM inspection_verdicts v WHERE v.claim_id=c.id)
        """,
    )

    # 当班演示班：名额两本、尚无领册，领册接口可直接按新证据选册
    conn.execute(
        """
        INSERT INTO inspection_shifts
            (code,title,edition,anchor_copy,quota,status,created_by)
        VALUES ('SHIFT-TRIAGE-001','《风车洼的手套》第一印同类错页拆验班','WIND-P1',
                'WIND-BAG-04',2,'open','operator')
        ON CONFLICT(code) DO NOTHING
        """,
    )


def seed(conn):
    conn.execute(
        "INSERT INTO picture_titles(code,title) VALUES ('WIND-BOOK','风车洼的手套') ON CONFLICT(code) DO NOTHING",
    )
    conn.execute(
        """
        INSERT INTO picture_editions(code,title_code,printing,copy_policy) VALUES
          ('WIND-P1','WIND-BOOK','第一印','donor_only'),('WIND-P2','WIND-BOOK','第二印','workshop_authorized')
        ON CONFLICT(code) DO NOTHING
        """
    )
    conn.execute(
        """
        INSERT INTO circulating_copies(code,edition,lending_route) VALUES
          ('WIND-BAG-04','WIND-P1','竹桥亲子阅读包'),('WIND-BAG-09','WIND-P2','乡邮流动绘本包')
        ON CONFLICT(code) DO NOTHING
        """
    )
    conn.execute(
        """
        INSERT INTO loose_leaves(code,edition,origin,origin_ref) VALUES
          ('LEAF-DONOR-2','WIND-P1','donor','SHELF-DONOR-82'),
          ('LEAF-WRONG-2','WIND-P2','donor','SHELF-DONOR-99'),
          ('LEAF-REPRO-2','WIND-P1','workshop_copy','LOCAL-WORKSHOP-10')
        ON CONFLICT(code) DO NOTHING
        """
    )
    rng = Random(700401)
    prototype = {pos: "".join(str(rng.randrange(2)) for _ in range(24)) for pos in range(1, 7)}
    with conn.cursor() as cursor:
        for code in ("WIND-P1", "WIND-P2"):
            for number, base in prototype.items():
                direction = "left" if number % 2 else "right"
                master = changed(base, number) if code == "WIND-P2" and number != 2 else base
                cursor.execute(
                    """
                    INSERT INTO atlas_leaves(edition,leaf_no,binding_side,shape_bits) VALUES(%s,%s,%s,%s)
                    ON CONFLICT(edition,leaf_no) DO NOTHING
                    """, (code, number, direction, master),
                )
                cursor.executemany(
                    """
                    INSERT INTO atlas_replicates(edition,leaf_no,sample_ref,shape_bits) VALUES(%s,%s,%s,%s)
                    ON CONFLICT(sample_ref) DO NOTHING
                    """,
                    [(code, number, f"{code}-{number}-A", master),
                     (code, number, f"{code}-{number}-B", changed(master, (2 * number) % 24))],
                )
    seed_triage(conn, prototype)
