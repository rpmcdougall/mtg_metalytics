-- One row per archetype in the rules seed: is it still legal to play after the bans in
-- seeds/banlist.csv? (D20)
-- An archetype is DEAD when every one of its rule variants requires a banned card: no legal
-- version of it can exist. If at least one variant survives, the archetype survives.
-- Decks that merely *played* a banned card (e.g. Malevolent Rumble in Amulet Titan) are
-- tracked per deck in int_deck_archetypes.has_banned_card, not here.
with banned as (
    select distinct lower(trim(split_part(card_name, ' // ', 1))) as card_key
    from {{ ref('banlist') }}
),

variants as (
    select
        r.archetype,
        r.variant,
        bool_or(b.card_key is not null)                                 as requires_banned,
        string_agg(distinct r.card_name, ', ') filter (where b.card_key is not null)
                                                                        as banned_cards
    from {{ ref('archetype_rules') }} as r
    left join banned as b
      on b.card_key = lower(trim(split_part(r.card_name, ' // ', 1)))
    group by r.archetype, r.variant
)

select
    archetype,
    count(*)                                            as n_variants,
    count(*) filter (where requires_banned)             as n_banned_variants,
    bool_and(requires_banned)                           as is_dead,
    string_agg(distinct banned_cards, ', ')             as banned_cards
from variants
group by archetype
