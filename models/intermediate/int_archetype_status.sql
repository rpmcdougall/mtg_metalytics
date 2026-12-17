-- One row per archetype in the rules seed: is it still legal to play after the bans in
-- seeds/banlist.csv? (D20)
-- An archetype is DEAD when every one of its rule variants requires a banned card: no legal
-- version of it can exist. If at least one variant survives, the archetype survives.
-- Decks that merely *played* a banned card (e.g. Malevolent Rumble in Amulet Titan) are
-- tracked per deck in int_deck_archetypes.has_banned_card, not here.
-- name_status (D25): 'confirmed' or 'likely' (name inferred, not yet confirmed by the owner);
-- the seed holds one value per archetype, so any 'likely' row makes the archetype likely.
with banned as (
    select distinct {{ card_key('card_name') }} as card_key
    from {{ ref('banlist') }}
    {% if var('as_of', '') %}
    where banned_on <= date '{{ var('as_of', '') }}'  -- D32: bans announced by as_of only
    {% endif %}
),

variants as (
    select
        r.archetype,
        r.variant,
        bool_or(b.card_key is not null)                                 as requires_banned,
        bool_or(r.name_status = 'likely')                               as name_is_likely,
        string_agg(distinct r.card_name, ', ') filter (where b.card_key is not null)
                                                                        as banned_cards
    from {{ ref('archetype_rules') }} as r
    left join banned as b
      on b.card_key = {{ card_key('r.card_name') }}
    group by r.archetype, r.variant
)

select
    archetype,
    count(*)                                            as n_variants,
    count(*) filter (where requires_banned)             as n_banned_variants,
    bool_and(requires_banned)                           as is_dead,
    string_agg(distinct banned_cards, ', ')             as banned_cards,
    case when bool_or(name_is_likely) then 'likely' else 'confirmed' end as name_status
from variants
group by archetype
