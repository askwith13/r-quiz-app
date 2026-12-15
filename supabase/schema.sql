-- R Quiz: Supabase (PostgreSQL) schema
-- Run once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
-- Safe to re-run: every statement is idempotent.
--
-- Design:
--   * The app (Streamlit) can only INSERT scores and call the leaderboard function.
--   * Nobody using the public/anon key can read the raw table (answers, timestamps, names).
--   * The leaderboard shows each player's BEST attempt in the period, by display name.

-- 1. Table ------------------------------------------------------------------
create table if not exists public.quiz_scores (
    id            bigint generated always as identity primary key,
    created_at    timestamptz not null default now(),
    player_name   text        not null default 'anonymous',
    score         integer     not null,
    total         integer     not null,
    percent       numeric(5,1) generated always as (round(100.0 * score / total, 1)) stored,
    answers       text,
    quiz_version  text,
    constraint quiz_scores_total_positive  check (total > 0 and total <= 500),
    constraint quiz_scores_score_in_range  check (score between 0 and total),
    constraint quiz_scores_name_length     check (char_length(btrim(player_name)) between 1 and 40),
    constraint quiz_scores_answers_length  check (answers is null or char_length(answers) <= 600)
);

create index if not exists quiz_scores_created_at_idx on public.quiz_scores (created_at desc);
create index if not exists quiz_scores_player_idx     on public.quiz_scores (lower(btrim(player_name)));

-- 2. Row Level Security -----------------------------------------------------
alter table public.quiz_scores enable row level security;

-- Anyone holding the anon/publishable key may add a score row ...
drop policy if exists "anon can insert scores" on public.quiz_scores;
create policy "anon can insert scores"
    on public.quiz_scores
    for insert
    to anon, authenticated
    with check (true);   -- the CHECK constraints above do the validation

-- ... but there is deliberately NO select/update/delete policy, so the raw table stays private.
revoke all on public.quiz_scores from anon, authenticated;
grant insert on public.quiz_scores to anon, authenticated;

-- 3. Leaderboard function ---------------------------------------------------
-- period: 'week' (Monday start), 'month', or 'all'; calendar boundaries in India time (IST).
-- One row per player (case-insensitive name): their best percentage in the period.
-- Ties: higher raw score first, then the earliest achievement.
create or replace function public.get_leaderboard(period text default 'week', lim integer default 10)
returns table (
    rank        bigint,
    player_name text,
    percent     numeric,
    score       integer,
    total       integer,
    achieved_on date,
    attempts    bigint
)
language sql
stable
security definer
set search_path = public
as $$
    with bounds as (
        select case lower(coalesce(period, 'week'))
                 when 'week'  then date_trunc('week',  now() at time zone 'Asia/Kolkata')
                 when 'month' then date_trunc('month', now() at time zone 'Asia/Kolkata')
                 else timestamp '-infinity'
               end as start_local
    ),
    in_period as (
        select s.*,
               lower(btrim(s.player_name)) as key
        from public.quiz_scores s, bounds b
        where (s.created_at at time zone 'Asia/Kolkata') >= b.start_local
          and lower(btrim(s.player_name)) <> 'anonymous'
    ),
    best as (
        select distinct on (key)
               key, btrim(player_name) as player_name, percent, score, total, created_at
        from in_period
        order by key, percent desc, score desc, created_at asc
    ),
    counts as (
        select key, count(*) as attempts from in_period group by key
    )
    select row_number() over (order by b.percent desc, b.score desc, b.created_at asc) as rank,
           b.player_name,
           b.percent,
           b.score,
           b.total,
           (b.created_at at time zone 'Asia/Kolkata')::date as achieved_on,
           c.attempts
    from best b
    join counts c using (key)
    order by rank
    limit greatest(1, least(coalesce(lim, 10), 50));
$$;

revoke all on function public.get_leaderboard(text, integer) from public;
grant execute on function public.get_leaderboard(text, integer) to anon, authenticated;

-- 4. Quick checks (optional) -------------------------------------------------
-- select * from public.get_leaderboard('week', 10);
-- select * from public.get_leaderboard('month', 10);
-- Admin view of everything (run in the SQL editor, which uses the postgres role):
-- select * from public.quiz_scores order by created_at desc limit 50;
