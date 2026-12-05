-- Durable core (docs/DESIGN.md §3, §7; SECURITY.md §5a). Safe to run repeatedly.

CREATE TABLE IF NOT EXISTS runs (
    run_id     text PRIMARY KEY,
    project    text NOT NULL,
    sim_start  date NOT NULL,
    note       text,
    created    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS events (
    id         bigserial PRIMARY KEY,
    run_id     text NOT NULL REFERENCES runs(run_id),
    job_id     text NOT NULL,
    type       text NOT NULL,
    payload    jsonb NOT NULL DEFAULT '{}'::jsonb,
    sim_time   timestamp NOT NULL,
    wall_time  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS events_run_job ON events (run_id, job_id, id);

-- Outbox: one row per side effect. The primary key is what makes "never twice" exact.
CREATE TABLE IF NOT EXISTS actions (
    run_id       text NOT NULL REFERENCES runs(run_id),
    idem_key     text NOT NULL,
    job_id       text NOT NULL,
    action_type  text NOT NULL,
    target       text NOT NULL,
    payload      jsonb NOT NULL DEFAULT '{}'::jsonb,
    status       text NOT NULL CHECK (status IN ('intended', 'completed', 'failed')),
    result       jsonb,
    approval_id  text,
    attempts     int NOT NULL DEFAULT 0,
    updated      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, idem_key)
);

ALTER TABLE actions ADD COLUMN IF NOT EXISTS risk text NOT NULL DEFAULT 'read';
ALTER TABLE actions ADD COLUMN IF NOT EXISTS preapproved boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS approvals (
    approval_id     text PRIMARY KEY,
    run_id          text NOT NULL REFERENCES runs(run_id),
    job_id          text NOT NULL,
    idem_key        text NOT NULL,
    summary         text NOT NULL,
    amount_usd      numeric,
    requested_role  text NOT NULL,
    routed_to       text NOT NULL,
    route_reason    text,
    status          text NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
    decided_by      text,
    reason          text,
    created         timestamptz NOT NULL DEFAULT now(),
    decided         timestamptz,
    UNIQUE (run_id, idem_key)
);

-- The event log is append-only, even for the owning role.
CREATE OR REPLACE FUNCTION events_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'events table is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE TRIGGER events_no_update_delete
    BEFORE UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION events_append_only();

CREATE OR REPLACE TRIGGER events_no_truncate
    BEFORE TRUNCATE ON events
    FOR EACH STATEMENT EXECUTE FUNCTION events_append_only();
