-- Strata: deleting reports and accounts, and guest reports that expire.
-- Run once after 0001, in the SQL editor.
--
-- Deleting a report removes its files and clears its file name and error, but keeps the row as a bare usage
-- record (owner, when, whether it finished, cost). The monthly spend and the report limits are counted from these
-- rows, so deleting a report can't make the budget look unspent or give back a day's reports.
-- Deleting an account removes the sign-in; its rows lose their owner and stay only as anonymous usage records.

begin;

-- An account's usage records outlive it, with no owner
alter table public.reports drop constraint reports_owner_id_fkey;
alter table public.reports add constraint reports_owner_id_fkey
    foreign key (owner_id) references auth.users (id) on delete set null;

alter table public.reports alter column dataset_name drop not null;
alter table public.reports add column expires_at timestamptz;  -- a guest's report: deleted at this time
alter table public.reports add column deleted_at timestamptz;

-- A live report has an owner (examples aside) and a file name; a deleted one keeps nothing about the file
alter table public.reports drop constraint if exists reports_check;
alter table public.reports add constraint reports_owner_unless_example_or_deleted
    check (is_example or owner_id is not null or deleted_at is not null);
alter table public.reports add constraint reports_live_have_a_name
    check (deleted_at is not null or dataset_name is not null);
alter table public.reports add constraint reports_deleted_keep_no_content
    check (deleted_at is null or (dataset_name is null and error is null));

create index reports_expiring on public.reports (expires_at) where expires_at is not null and deleted_at is null;

-- Deleted and expired reports are no longer readable, even by their owner
drop policy "read own reports and examples" on public.reports;
create policy "read own reports and examples" on public.reports
    for select using (
        deleted_at is null
        and (expires_at is null or expires_at > now())
        and (owner_id = auth.uid() or is_example)
    );

commit;
