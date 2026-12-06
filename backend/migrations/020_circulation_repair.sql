CREATE TABLE circulating_copies (
    code text PRIMARY KEY,
    edition text NOT NULL REFERENCES picture_editions(code),
    lending_route text NOT NULL
);
CREATE TABLE repair_cases (
    code text PRIMARY KEY,
    copy_code text NOT NULL REFERENCES circulating_copies(code),
    leaf_no integer NOT NULL CHECK(leaf_no BETWEEN 1 AND 64),
    fault text NOT NULL CHECK(fault IN ('missing','misbound')),
    opened_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE loose_leaves (
    code text PRIMARY KEY,
    edition text NOT NULL REFERENCES picture_editions(code),
    origin text NOT NULL CHECK(origin IN ('donor','workshop_copy')),
    origin_ref text NOT NULL UNIQUE
);
CREATE TABLE leaf_samples (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    repair text NOT NULL REFERENCES repair_cases(code),
    loose_leaf text NOT NULL REFERENCES loose_leaves(code),
    scan_ref text NOT NULL UNIQUE,
    shape_bits text NOT NULL CHECK(shape_bits ~ '^[01]{24}$')
);
