-- 借阅岗「同印次已签册错页同类拆验」工作流
-- 班(shift) -> 领册声明(claim, 幂等) -> 拆验回填(verdict)
-- 签收照(signoff)与签收采点(signoff_points)只追加、不被选册流程改写。

CREATE TABLE inspection_shifts (
    code text PRIMARY KEY,
    title text NOT NULL DEFAULT '',
    edition text NOT NULL REFERENCES picture_editions(code),
    anchor_copy text NOT NULL REFERENCES circulating_copies(code),
    anchor_repair text REFERENCES repair_cases(code),
    quota integer NOT NULL DEFAULT 2 CHECK (quota BETWEEN 1 AND 64),
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    created_by text NOT NULL REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    closed_at timestamptz
);

-- 原签收记录：一本册一条签收照，永久留档
CREATE TABLE copy_signoffs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    copy_code text NOT NULL UNIQUE REFERENCES circulating_copies(code),
    signoff_ref text NOT NULL UNIQUE,
    signed_by text NOT NULL REFERENCES users(username),
    signed_at timestamptz NOT NULL DEFAULT now(),
    note text NOT NULL DEFAULT ''
);

-- 签收采点：签收时按应装位置(leaf_no)采集的 24 位二值图样
CREATE TABLE signoff_points (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    signoff_id bigint NOT NULL REFERENCES copy_signoffs(id),
    copy_code text NOT NULL REFERENCES circulating_copies(code),
    leaf_no integer NOT NULL CHECK (leaf_no BETWEEN 1 AND 64),
    shape_bits text NOT NULL CHECK (shape_bits ~ '^[01]{24}$'),
    captured_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (copy_code, leaf_no)
);
CREATE INDEX signoff_points_copy_idx ON signoff_points(copy_code);

-- 领册记录：同一班内 request_key 保证重试仍领原册，(shift,copy) 保证不重复占名额
CREATE TABLE inspection_claims (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shift_code text NOT NULL REFERENCES inspection_shifts(code),
    copy_code text NOT NULL REFERENCES circulating_copies(code),
    station text NOT NULL DEFAULT 'desk',
    request_key text NOT NULL,
    rank_no integer NOT NULL CHECK (rank_no >= 1),
    score numeric(12, 6) NOT NULL,
    reason jsonb NOT NULL DEFAULT '{}'::jsonb,
    evidence_snapshot jsonb NOT NULL DEFAULT '{}'::jsonb,
    claimed_by text NOT NULL REFERENCES users(username),
    claimed_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (shift_code, request_key),
    UNIQUE (shift_code, copy_code)
);
CREATE INDEX inspection_claims_shift_idx ON inspection_claims(shift_code, id);
CREATE INDEX inspection_claims_copy_idx ON inspection_claims(copy_code);

-- 每拆一本回填一次对错；有回填的册子即为「已验册」，后续选册跳过
CREATE TABLE inspection_verdicts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    claim_id bigint NOT NULL UNIQUE REFERENCES inspection_claims(id),
    shift_code text NOT NULL REFERENCES inspection_shifts(code),
    copy_code text NOT NULL REFERENCES circulating_copies(code),
    result text NOT NULL CHECK (result IN ('correct', 'wrong')),
    found_leaf_no integer CHECK (found_leaf_no BETWEEN 1 AND 64),
    detail text NOT NULL DEFAULT '',
    recorded_by text NOT NULL REFERENCES users(username),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX inspection_verdicts_shift_idx ON inspection_verdicts(shift_code);
CREATE INDEX inspection_verdicts_copy_idx ON inspection_verdicts(copy_code);
