CREATE TABLE picture_titles (
    code text PRIMARY KEY,
    title text NOT NULL
);
CREATE TABLE picture_editions (
    code text PRIMARY KEY,
    title_code text NOT NULL REFERENCES picture_titles(code),
    printing text NOT NULL,
    copy_policy text NOT NULL CHECK(copy_policy IN ('donor_only','workshop_authorized')),
    UNIQUE(title_code,printing)
);
CREATE TABLE atlas_leaves (
    edition text NOT NULL REFERENCES picture_editions(code),
    leaf_no integer NOT NULL CHECK(leaf_no BETWEEN 1 AND 64),
    binding_side text NOT NULL CHECK(binding_side IN ('left','right')),
    shape_bits text NOT NULL CHECK(shape_bits ~ '^[01]{24}$'),
    PRIMARY KEY(edition,leaf_no)
);
CREATE TABLE atlas_replicates (
    edition text NOT NULL,
    leaf_no integer NOT NULL,
    sample_ref text NOT NULL UNIQUE,
    shape_bits text NOT NULL CHECK(shape_bits ~ '^[01]{24}$'),
    FOREIGN KEY(edition,leaf_no) REFERENCES atlas_leaves(edition,leaf_no)
);
