-- Strata: the first database schema (D-028, D-036, D-048).
-- Run once in a Supabase project (SQL editor, or `supabase db push`). Accounts, passwords and linked Google /
-- Microsoft / GitHub sign-ins live in Supabase Auth (auth.users); these tables hold everything else.
--
-- Who can see what is enforced here, by row level security, so a bug in the app can't leak another user's data:
--   * a signed-in user reads only their own profile and reports, and edits only their names and username
--   * example reports (our sample datasets) are readable by everyone
--   * only the server (the service role key, which bypasses row level security) creates reports, records costs,
--     changes settings and reads the network protections


-- ---------------------------------------------------------------------------------------------------------------
-- profiles: one row per person (guests have none until they sign up)
-- ---------------------------------------------------------------------------------------------------------------
create table public.profiles (
    id          uuid primary key references auth.users (id) on delete cascade,
    first_name  text not null check (char_length(first_name) between 1 and 60),
    last_name   text not null check (char_length(last_name) between 1 and 60),
    -- letters, digits and underscores; unique ignoring capitals (index below)
    username    text not null check (username ~ '^[A-Za-z0-9_]{3,30}$'),
    created_at  timestamptz not null default now()
);
create unique index profiles_username_unique on public.profiles (lower(username));

alter table public.profiles enable row level security;

create policy "read own profile" on public.profiles
    for select using (auth.uid() = id);
create policy "create own profile" on public.profiles
    for insert with check (auth.uid() = id);
create policy "edit own profile" on public.profiles
    for update using (auth.uid() = id) with check (auth.uid() = id);

-- A user may change their names and username, never their id or join date
revoke update on public.profiles from authenticated;
grant update (first_name, last_name, username) on public.profiles to authenticated;


-- ---------------------------------------------------------------------------------------------------------------
-- reports: one row per analysis (replaces the job.json files). Usage and monthly spend are counted from here
-- ---------------------------------------------------------------------------------------------------------------
create table public.reports (
    id            text primary key check (id ~ '^[0-9a-f]{32}$'),
    owner_id      uuid references auth.users (id) on delete cascade,  -- a guest's anonymous sign-in, or a user
    is_example    boolean not null default false,  -- our sample datasets: no owner, readable by everyone
    dataset_name  text not null check (char_length(dataset_name) between 1 and 200),
    status        text not null check (status in ('queued', 'running', 'done', 'failed')),
    step          text not null default '',
    error         text,
    -- why it failed: the user's file or choice, or ours (refunded, D-036)
    failure       text check (failure in ('file_unreadable', 'unknown_target', 'unexpected', 'ai_unavailable', 'timeout')),
    refunded      boolean not null default false,  -- a refunded report doesn't count against the user's limits
    cost_usd      numeric(10, 6) not null default 0 check (cost_usd >= 0),  -- real cost from the metrics
    created_at    timestamptz not null default now(),
    finished_at   timestamptz,
    check (is_example or owner_id is not null)
);
create index reports_owner_created on public.reports (owner_id, created_at desc);
create index reports_created on public.reports (created_at);

alter table public.reports enable row level security;

create policy "read own reports and examples" on public.reports
    for select using (owner_id = auth.uid() or is_example);
-- No insert, update or delete policies: only the server writes reports


-- ---------------------------------------------------------------------------------------------------------------
-- site_settings: exactly one row. Topping up = raising monthly_budget_usd
-- ---------------------------------------------------------------------------------------------------------------
create table public.site_settings (
    id                  smallint primary key default 1 check (id = 1),
    monthly_budget_usd  numeric(8, 2) not null default 15 check (monthly_budget_usd >= 0),
    warning_at_usd      numeric(8, 2) not null default 12 check (warning_at_usd >= 0),
    -- the month whose "only a few reports left" email was sent, so the owner gets one email, not one per report
    warning_sent_for    date
);
insert into public.site_settings (id) values (1) on conflict do nothing;

alter table public.site_settings enable row level security;
-- No policies: server only


-- ---------------------------------------------------------------------------------------------------------------
-- network_events: sign-up and guest-report protections. "network" is a scrambled (keyed hash) form of the IP
-- address, never the address itself; rows older than 31 days are deleted by the server
-- ---------------------------------------------------------------------------------------------------------------
create table public.network_events (
    id          bigint generated always as identity primary key,
    network     text not null check (char_length(network) = 64),
    kind        text not null check (kind in ('signup', 'guest_report')),
    created_at  timestamptz not null default now()
);
create index network_events_lookup on public.network_events (network, kind, created_at);

alter table public.network_events enable row level security;
-- No policies: server only


-- ---------------------------------------------------------------------------------------------------------------
-- Report files (PDF, notebook, analysis.json, the cleaned upload): a private bucket. No storage policies, so only
-- the server reads and writes; users download through short-lived signed links the server creates
-- ---------------------------------------------------------------------------------------------------------------
insert into storage.buckets (id, name, public) values ('reports', 'reports', false) on conflict (id) do nothing;
