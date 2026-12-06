"""Set up fictional lending copies and reproducible synthetic shapes for two printings."""
from random import Random


def changed(bits, index):
    return bits[:index] + str(1 - int(bits[index])) + bits[index + 1:]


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
