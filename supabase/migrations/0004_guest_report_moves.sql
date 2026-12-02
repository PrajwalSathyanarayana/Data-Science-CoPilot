-- Strata: a guest's report moves to the account they sign in to. Run once after 0003, in the SQL editor.
--
-- A guest who signs in to an account they already have (a different ID from the guest's) brings their guest
-- report with them: the report's owner becomes the account, and moved_from keeps the guest's ID. The limits
-- count a moved report for the guest it came from, never for the account, so moving it can neither use up the
-- account's reports for the day nor give the guest a second free report.

begin;

-- No foreign key: the guest's sign-in is deleted by the clean-up once it has no report left
alter table public.reports add column moved_from uuid;

create index reports_moved_from on public.reports (moved_from, created_at) where moved_from is not null;

commit;
