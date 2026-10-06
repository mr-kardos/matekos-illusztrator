-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- The index of figures (one row per figure) and a private bucket for their files.
-- Row level security is on with no policies: only the app's server, with the service key, can read
-- or write; nothing is reachable with the public key.

create table if not exists public.figures (
  folder      text primary key,
  user_name   text not null,
  mode        text,
  title       text,
  ok          boolean default false,
  cost_usd    double precision default 0,
  versions    integer default 1,
  demo        boolean default false,
  files       jsonb default '[]'::jsonb,
  created_at  timestamptz default now()
);
alter table public.figures enable row level security;

insert into storage.buckets (id, name, public)
values ('figures', 'figures', false)
on conflict (id) do nothing;

-- Added later (scores and benchmark runs). Running this whole file again is safe.
alter table public.figures add column if not exists score jsonb;
alter table public.figures add column if not exists score_total double precision;
alter table public.figures add column if not exists bench_run text;
alter table public.figures add column if not exists bench_task text;
alter table public.figures add column if not exists bytes bigint;            -- the figure's size (storage guard)
