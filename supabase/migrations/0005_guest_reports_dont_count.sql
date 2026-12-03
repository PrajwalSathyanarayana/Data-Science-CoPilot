-- Strata: the free guest report doesn't count against the account the guest becomes. Run once after 0004, in the
-- SQL editor, BEFORE the server version that uses it goes live (the server saves and reads this column).
--
-- Everyone gets 1 free report as a guest; signing up adds 2 a day and 10 a month on top. A guest who signs up
-- keeps their user ID, so their guest report becomes the account's own: made_as_guest marks it, and the account's
-- daily and monthly counts skip it. While still a guest, the report still counts, so a guest gets only one.

begin;

alter table public.reports add column made_as_guest boolean not null default false;

-- Reports known to come from guests: ones still waiting to expire (guests' own), and ones moved to an account
-- (moved_from is always a guest). A guest who already signed up has no mark left to find, so theirs stays counted.
update public.reports set made_as_guest = true where expires_at is not null or moved_from is not null;

commit;
