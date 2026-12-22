-- kybguard isolated Postgres schema with pgvector HNSW, tsvector GIN, RLS, and RPCs.
-- Safe to run multiple times (idempotent DDL).

create extension if not exists vector;
create extension if not exists pgcrypto;

create table if not exists public.kybguard_workspaces (
    workspace_id text primary key check (workspace_id ~ '^[a-zA-Z0-9_-]{3,64}$'),
    label text not null default 'KYB Compliance Desk',
    is_demo boolean not null default false,
    created_at timestamptz not null default now()
);

create table if not exists public.kybguard_dossiers (
    dossier_id text primary key,
    workspace_id text not null references public.kybguard_workspaces(workspace_id) on delete cascade,
    company_name text not null,
    registration_id text not null,
    jurisdiction text not null check (char_length(jurisdiction) = 2),
    iban text not null default '',
    iban_country text not null default '',
    declared_payload jsonb not null default '{}'::jsonb,
    registry_payload jsonb not null default '{}'::jsonb,
    ubo_summary jsonb not null default '{}'::jsonb,
    screening_results jsonb not null default '[]'::jsonb,
    discrepancies jsonb not null default '[]'::jsonb,
    compliance_memo jsonb not null default '{}'::jsonb,
    risk_score integer not null default 0 check (risk_score >= 0 and risk_score <= 100),
    risk_tier text not null default 'LOW' check (risk_tier in ('LOW', 'MEDIUM', 'HIGH')),
    status text not null default 'hitl_review' check (status in ('cleared', 'hitl_review', 'escalated_hold', 'approved', 'rejected')),
    reviewer_name text,
    decision_note text,
    decided_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_kybguard_dossiers_workspace_created
    on public.kybguard_dossiers (workspace_id, created_at desc);

create index if not exists idx_kybguard_dossiers_workspace_status
    on public.kybguard_dossiers (workspace_id, status);

create table if not exists public.kybguard_ubo_nodes (
    id uuid primary key default gen_random_uuid(),
    dossier_id text not null references public.kybguard_dossiers(dossier_id) on delete cascade,
    workspace_id text not null references public.kybguard_workspaces(workspace_id) on delete cascade,
    entity_name text not null,
    entity_type text not null check (entity_type in ('applicant', 'legal_entity', 'natural_person', 'senior_manager')),
    parent_name text,
    ownership_pct numeric(7,4) not null default 0 check (ownership_pct >= 0 and ownership_pct <= 100),
    effective_stake_pct numeric(7,4) not null default 0 check (effective_stake_pct >= 0 and effective_stake_pct <= 100),
    is_ubo boolean not null default false,
    control_basis text not null default 'none' check (control_basis in ('equity_threshold', 'senior_management_fallback', 'intermediate_holding', 'applicant', 'none')),
    created_at timestamptz not null default now()
);

create index if not exists idx_kybguard_ubo_nodes_dossier
    on public.kybguard_ubo_nodes (dossier_id);

create table if not exists public.kybguard_watchlist (
    id text primary key,
    workspace_id text not null default '__global__',
    list_source text not null default 'EVAL_SYNTHETIC',
    entity_name text not null,
    normalized_name text not null,
    normalized_core text not null,
    entity_type text not null check (entity_type in ('individual', 'entity', 'pep')),
    country text not null default '',
    program text not null default '',
    is_synthetic boolean not null default true,
    embedding extensions.vector(384) not null,
    tsv tsvector generated always as (
        to_tsvector('simple', coalesce(entity_name, '') || ' ' || coalesce(normalized_name, '') || ' ' || coalesce(program, ''))
    ) stored,
    created_at timestamptz not null default now()
);

create index if not exists idx_kybguard_watchlist_workspace
    on public.kybguard_watchlist (workspace_id);

create index if not exists idx_kybguard_watchlist_tsv
    on public.kybguard_watchlist using gin (tsv);

create index if not exists idx_kybguard_watchlist_embedding_hnsw
    on public.kybguard_watchlist using hnsw (embedding extensions.vector_cosine_ops)
    with (m = 16, ef_construction = 64);

create table if not exists public.kybguard_audit_log (
    id uuid primary key default gen_random_uuid(),
    workspace_id text not null references public.kybguard_workspaces(workspace_id) on delete cascade,
    dossier_id text,
    event_type text not null,
    actor text not null default 'system',
    details jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_kybguard_audit_workspace_created
    on public.kybguard_audit_log (workspace_id, created_at desc);

create table if not exists public.kybguard_webhook_outbox (
    id uuid primary key default gen_random_uuid(),
    workspace_id text not null references public.kybguard_workspaces(workspace_id) on delete cascade,
    dossier_id text not null references public.kybguard_dossiers(dossier_id) on delete cascade,
    target_url text not null,
    event_type text not null,
    payload jsonb not null default '{}'::jsonb,
    signature text not null default '',
    status text not null check (status in ('delivered', 'failed', 'blocked')),
    http_status integer,
    error_message text,
    created_at timestamptz not null default now()
);

create index if not exists idx_kybguard_webhook_dossier_created
    on public.kybguard_webhook_outbox (dossier_id, created_at desc);

create table if not exists public.kybguard_rate_limits (
    bucket_key text primary key,
    window_start timestamptz not null default now(),
    request_count integer not null default 0
);

-- Enable Row Level Security on every kybguard table.
-- Service role bypasses RLS; anon and authenticated clients have no direct table access.
alter table public.kybguard_workspaces enable row level security;
alter table public.kybguard_dossiers enable row level security;
alter table public.kybguard_ubo_nodes enable row level security;
alter table public.kybguard_watchlist enable row level security;
alter table public.kybguard_audit_log enable row level security;
alter table public.kybguard_webhook_outbox enable row level security;
alter table public.kybguard_rate_limits enable row level security;

-- Atomic fixed-window rate limiter RPC
create or replace function public.kybguard_consume_rate_limit(
    p_bucket_key text,
    p_limit integer,
    p_window_seconds integer default 60
)
returns table(allowed boolean, current_count integer, retry_after_seconds integer)
language plpgsql
security definer
set search_path = public, extensions
as $$
declare
    v_now timestamptz := now();
    v_row public.kybguard_rate_limits%rowtype;
begin
    insert into public.kybguard_rate_limits (bucket_key, window_start, request_count)
    values (p_bucket_key, v_now, 1)
    on conflict (bucket_key) do update
    set
        request_count = case
            when public.kybguard_rate_limits.window_start + make_interval(secs => p_window_seconds) <= v_now
            then 1
            else public.kybguard_rate_limits.request_count + 1
        end,
        window_start = case
            when public.kybguard_rate_limits.window_start + make_interval(secs => p_window_seconds) <= v_now
            then v_now
            else public.kybguard_rate_limits.window_start
        end
    returning * into v_row;

    if v_row.request_count > p_limit then
        return query select
            false,
            v_row.request_count,
            greatest(1, ceil(extract(epoch from (v_row.window_start + make_interval(secs => p_window_seconds) - v_now)))::integer);
    else
        return query select true, v_row.request_count, 0;
    end if;
end;
$$;

-- Hybrid pgvector cosine + tsvector/substring RPC scoped to global synthetic + workspace entries
create or replace function public.kybguard_match_watchlist(
    p_workspace_id text,
    p_query_embedding extensions.vector(384),
    p_query_text text default '',
    p_limit integer default 12
)
returns table(
    id text,
    workspace_id text,
    list_source text,
    entity_name text,
    normalized_name text,
    normalized_core text,
    entity_type text,
    country text,
    program text,
    is_synthetic boolean,
    cosine_similarity double precision,
    lexical_rank double precision
)
language sql
stable
security definer
set search_path = public, extensions
as $$
    with params as (
        select
            greatest(1, least(p_limit, 50)) as lim,
            lower(trim(coalesce(p_query_text, ''))) as qtext
    ),
    vec_hits as (
        select w.id
        from public.kybguard_watchlist w, params p
        where w.workspace_id in ('__global__', p_workspace_id)
        order by w.embedding <=> p_query_embedding asc
        limit (select lim from params)
    ),
    lex_hits as (
        select w.id
        from public.kybguard_watchlist w, params p
        where w.workspace_id in ('__global__', p_workspace_id)
          and p.qtext <> ''
          and (
              w.tsv @@ plainto_tsquery('simple', p.qtext)
              or w.normalized_core like '%' || p.qtext || '%'
          )
        order by ts_rank(w.tsv, plainto_tsquery('simple', p.qtext)) desc
        limit (select lim from params)
    ),
    candidate_ids as (
        select id from vec_hits
        union
        select id from lex_hits
    ),
    scored as (
        select
            w.id,
            w.workspace_id,
            w.list_source,
            w.entity_name,
            w.normalized_name,
            w.normalized_core,
            w.entity_type,
            w.country,
            w.program,
            w.is_synthetic,
            greatest(0.0, 1.0 - (w.embedding <=> p_query_embedding))::double precision as cosine_similarity,
            case
                when p.qtext = '' then 0.0::double precision
                else (
                    ts_rank(w.tsv, plainto_tsquery('simple', p.qtext))::double precision
                    + case when w.normalized_core like '%' || p.qtext || '%' then 1.0::double precision else 0.0::double precision end
                )
            end as lexical_rank
        from public.kybguard_watchlist w
        join candidate_ids c on c.id = w.id
        cross join params p
    )
    select *
    from scored
    order by
        greatest(cosine_similarity, case when lexical_rank > 0.0 then 0.8 else 0.0 end) desc,
        cosine_similarity desc
    limit (select lim from params);
$$;

-- Restrict SECURITY DEFINER RPC execution to service_role only.
revoke execute on function public.kybguard_consume_rate_limit(text, integer, integer) from public, anon, authenticated;
grant execute on function public.kybguard_consume_rate_limit(text, integer, integer) to service_role;

revoke execute on function public.kybguard_match_watchlist(text, extensions.vector, text, integer) from public, anon, authenticated;
grant execute on function public.kybguard_match_watchlist(text, extensions.vector, text, integer) to service_role;
