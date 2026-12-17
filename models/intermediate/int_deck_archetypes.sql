-- One row per public deck: which archetype it belongs to.
--
-- Rule semantics (seeds/archetype_rules.csv):
--   * every row is a requirement: card_name with >= min_copies in the MAINBOARD
--   * rows are grouped into (archetype, variant) rule sets; a deck matches an archetype if ALL
--     requirements of ANY one of its variants are met (variants = "either of these packages")
--   * if several archetypes match, the lowest `priority` number wins (10 beats 20)
--   * no match -> 'Unknown'
with rules as (
    select
        archetype,
        variant,
        {{ card_key('card_name') }}  as card_key,
        min_copies,
        priority
    from {{ ref('archetype_rules') }}
),

rule_sizes as (
    select archetype, variant, min(priority) as priority, count(*) as n_requirements
    from rules
    group by archetype, variant
),

mainboards as (
    select tournament_id, player_key, card_key, sum(copies) as copies
    from {{ ref('int_decklists') }}
    where board = 'main'
    group by all
),

satisfied as (
    -- how many of each rule set's requirements each deck meets
    select m.tournament_id, m.player_key, r.archetype, r.variant, count(*) as n_met
    from mainboards as m
    join rules as r
      on r.card_key = m.card_key
     and m.copies >= r.min_copies
    group by all
),

banned_decks as (
    -- decks whose mainboard has a card from seeds/banlist.csv (D20)
    select distinct m.tournament_id, m.player_key
    from mainboards as m
    join {{ ref('banlist') }} as bl
      on {{ card_key('bl.card_name') }} = m.card_key
    {% if var('as_of', '') %}
    where bl.banned_on <= date '{{ var('as_of', '') }}'  -- D32: bans announced by as_of only
    {% endif %}
),

best_match as (
    select s.tournament_id, s.player_key, s.archetype, s.variant as archetype_variant
    from satisfied as s
    join rule_sizes as rs
      on rs.archetype = s.archetype
     and rs.variant = s.variant
     and s.n_met = rs.n_requirements          -- every requirement of this variant met
    qualify row_number() over (
        partition by s.tournament_id, s.player_key
        -- archetype name, then variant, break ties deterministically
        order by rs.priority, s.archetype, s.variant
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
    coalesce(b.archetype, 'Unknown') as archetype,
    b.archetype_variant,                         -- which rule set matched (null for Unknown)
    bd.player_key is not null as has_banned_card -- mainboard has a now-banned card (D20)
from {{ ref('int_standings') }} as st
join {{ ref('int_tournaments') }} as t using (tournament_id)
left join best_match as b using (tournament_id, player_key)
left join banned_decks as bd using (tournament_id, player_key)
where st.has_decklist
