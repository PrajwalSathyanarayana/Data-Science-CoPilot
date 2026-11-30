-- Strata: sign-up checks recorded per account, and finding guest sign-ins that were never used.
-- Run once after 0002, in the SQL editor.
--
-- Every account passes the sign-up checks (a permanent email address, at most 3 new accounts per network per day)
-- once. Supabase asks the server before it creates an account; a guest who turns their sign-in into an account is
-- checked the first time they start an analysis. Either way the account's ID is recorded here.

begin;

create table public.signup_checks (
    -- No foreign key: the server records the ID a moment before Supabase creates the account
    user_id     uuid primary key,
    checked_at  timestamptz not null default now()
);

alter table public.signup_checks enable row level security;
-- No policies: server only

-- Guest sign-ins older than `older_than` with no report left: the clean-up deletes them. Only the server may call
-- it, because it reads the sign-in table
create function public.stale_guests(older_than timestamptz)
returns table (id uuid)
language sql
stable
security definer
set search_path = ''
as $$
    select u.id
    from auth.users u
    where u.is_anonymous
      and u.created_at < older_than
      and not exists (select 1 from public.reports r where r.owner_id = u.id and r.deleted_at is null)
    limit 1000;
$$;

revoke execute on function public.stale_guests(timestamptz) from public, anon, authenticated;
grant execute on function public.stale_guests(timestamptz) to service_role;

commit;
