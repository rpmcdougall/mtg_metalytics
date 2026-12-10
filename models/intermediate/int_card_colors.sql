-- One row per card_key in the Scryfall colour seed (D27): Modern legal or banned cards.
--
-- colors        = Scryfall's card colours (front face for DFC / MDFC), WUBRG order, '' = colourless
-- cast_colors   = colours the mana cost strictly needs: its plain coloured symbols ({U}, {R}).
--   * Phyrexian symbols ({B/P}, {G/U/P}) need nothing: any deck can pay life (Dismember is '').
--   * Two-brid symbols ({2/W}) need nothing: two generic mana pays them.
--   * Split / adventure costs ('{1}{R} // {W}') need every half's colours (Wear // Tear is WR).
--   * No mana cost (lands, suspend-only cards like Living End) falls back to colors.
-- hybrid_colors = colours appearing in hybrid symbols ({G/W}, {R/G}); a deck needs ONE of them.
--                 Kitchen Finks: cast_colors '', hybrid_colors 'WG'.
-- A card fits a set of colours C when every cast_colors letter is in C and, if hybrid_colors is
-- not '', at least one of its letters is in C (exact for one hybrid pair, the common case).
-- is_land       = the front face is a land (an MDFC like Sink into Stupor is a spell first)
-- has_land_face = any face is a land: off-colour decks play these MDFCs as lands
with cards as (
    select
        card_key,
        card_name,
        coalesce(colors, '')     as colors,
        coalesce(mana_cost, '')  as mana_cost,
        coalesce(type_line, '')  as type_line
    from {{ ref('card_colors') }}
),

symbols as (
    select
        *,
        -- coloured symbols that need coloured mana: no Phyrexian (P) and no two-brid (digit)
        list_filter(
            regexp_extract_all(mana_cost, '\{([^}]+)\}', 1),
            lambda s: s not like '%P%' and not regexp_matches(s, '[0-9]')
        ) as paid
    from cards
),

needs as (
    select
        *,
        case
            when mana_cost = '' then colors
            else array_to_string(list_filter(paid, lambda s: s not like '%/%'), '')
        end                                                                 as plain_need,
        array_to_string(list_filter(paid, lambda s: s like '%/%'), '')      as hybrid_need
    from symbols
)

select
    card_key,
    card_name,
    colors,
    concat(
        case when plain_need like '%W%' then 'W' else '' end,
        case when plain_need like '%U%' then 'U' else '' end,
        case when plain_need like '%B%' then 'B' else '' end,
        case when plain_need like '%R%' then 'R' else '' end,
        case when plain_need like '%G%' then 'G' else '' end
    )                                               as cast_colors,
    concat(
        case when hybrid_need like '%W%' then 'W' else '' end,
        case when hybrid_need like '%U%' then 'U' else '' end,
        case when hybrid_need like '%B%' then 'B' else '' end,
        case when hybrid_need like '%R%' then 'R' else '' end,
        case when hybrid_need like '%G%' then 'G' else '' end
    )                                               as hybrid_colors,
    split_part(type_line, ' // ', 1) like '%Land%'  as is_land,
    type_line like '%Land%'                         as has_land_face
from needs
