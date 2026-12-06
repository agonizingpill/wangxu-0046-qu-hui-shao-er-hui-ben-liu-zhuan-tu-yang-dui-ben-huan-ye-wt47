CREATE TABLE reading_orientation_checks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sample bigint NOT NULL REFERENCES leaf_samples(id),
    checked_side text NOT NULL CHECK(checked_side IN ('left','right')),
    title_upright boolean NOT NULL,
    guide_ref text NOT NULL UNIQUE,
    witnessed_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE binding_releases (
    repair text PRIMARY KEY REFERENCES repair_cases(code),
    loose_leaf text NOT NULL UNIQUE REFERENCES loose_leaves(code),
    sample bigint NOT NULL UNIQUE REFERENCES leaf_samples(id),
    orientation_check bigint NOT NULL REFERENCES reading_orientation_checks(id),
    match_job bigint NOT NULL REFERENCES jobs(id),
    signed_by text NOT NULL REFERENCES users(username),
    signed_at timestamptz NOT NULL DEFAULT now()
);
