-- One row per public deck: which archetype it belongs to.
--
-- Rule semantics (seeds/archetype_rules.csv):
--   * every row for an archetype is a requirement: card_name with >= min_copies in the MAINBOARD
--   * a deck matches an archetype only if ALL of that archetype's requirements are met
--   * if several archetypes match, the lowest `priority` number wins (10 beats 20)
--   * no match -> 'Unknown'
with rules as (
    select
        archetype,
        lower(trim(split_part(card_name, ' // ', 1)))  as card_key,
        min_copies,
        priority
    from {{ ref('archetype_rules') }}
),

rule_sizes as (
    select archetype, min(priority) as priority, count(*) as n_requirements
    from rules
    group by archetype
),

mainboards as (
    select tournament_id, player_key, card_key, sum(copies) as copies
    from {{ ref('int_decklists') }}
    where board = 'main'
    group by all
),

satisfied as (
    -- how many of each archetype's requirements each deck meets
    select m.tournament_id, m.player_key, r.archetype, count(*) as n_met
    from mainboards as m
    join rules as r
      on r.card_key = m.card_key
     and m.copies >= r.min_copies
    group by all
),

best_match as (
    select s.tournament_id, s.player_key, s.archetype
    from satisfied as s
    join rule_sizes as rs
      on rs.archetype = s.archetype
     and s.n_met = rs.n_requirements          -- fully matched
    qualify row_number() over (
        partition by s.tournament_id, s.player_key
        order by rs.priority, s.archetype     -- archetype name breaks priority ties deterministically
    ) = 1
)

select
    st.tournament_id,
    st.player_key,
    st.player_name,
    st.standing,
    t.source,
    t.site,
    t.platform,
    t.event_type,
    t.start_at,
    t.start_week,
    coalesce(b.archetype, 'Unknown') as archetype
from {{ ref('int_standings') }} as st
join {{ ref('int_tournaments') }} as t using (tournament_id)
left join best_match as b using (tournament_id, player_key)
where st.has_decklist
