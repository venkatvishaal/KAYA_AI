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

-- Run-scoped project state used by the tools (phase 3). Seeded from data/<project>/ on first use.
CREATE TABLE IF NOT EXISTS run_seeded (
    run_id  text PRIMARY KEY REFERENCES runs(run_id)
);

CREATE TABLE IF NOT EXISTS mailbox_messages (
    run_id     text NOT NULL REFERENCES runs(run_id),
    email_id   text NOT NULL,
    thread_id  text NOT NULL,
    direction  text NOT NULL CHECK (direction IN ('in', 'out')),
    from_addr  text NOT NULL,
    to_addrs   jsonb NOT NULL,
    sent_at    timestamp NOT NULL,
    subject    text NOT NULL,
    body       text NOT NULL,
    idem_key   text,
    PRIMARY KEY (run_id, email_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS mailbox_messages_idem ON mailbox_messages (run_id, idem_key) WHERE idem_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS mailbox_drafts (
    run_id     text NOT NULL REFERENCES runs(run_id),
    draft_id   text NOT NULL,
    thread_id  text NOT NULL,
    to_addrs   jsonb NOT NULL,
    subject    text NOT NULL,
    body       text NOT NULL,
    created    timestamp NOT NULL,
    PRIMARY KEY (run_id, draft_id)
);

CREATE TABLE IF NOT EXISTS submittal_state (
    run_id        text NOT NULL REFERENCES runs(run_id),
    submittal_id  text NOT NULL,
    row           jsonb NOT NULL,
    updated_sim   timestamp,
    PRIMARY KEY (run_id, submittal_id)
);

CREATE TABLE IF NOT EXISTS po_state (
    run_id      text NOT NULL REFERENCES runs(run_id),
    po_number   text NOT NULL,
    row         jsonb NOT NULL,
    idem_key    text,
    PRIMARY KEY (run_id, po_number)
);
CREATE UNIQUE INDEX IF NOT EXISTS po_state_idem ON po_state (run_id, idem_key) WHERE idem_key IS NOT NULL;

-- Cache of LLM extractions (phase 4): saves free-tier quota and makes evaluation repeatable.
CREATE TABLE IF NOT EXISTS llm_cache (
    cache_key  text PRIMARY KEY,
    model      text NOT NULL,
    response   jsonb NOT NULL,
    meta       jsonb NOT NULL,
    created    timestamptz NOT NULL DEFAULT now()
);
