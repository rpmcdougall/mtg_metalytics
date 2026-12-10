-- One row per archetype: the colours its decks play (D27). Unknown gets no row.
-- Window: the sideboard window, the last {{ var('sideboard_window_days', 90) }} days anchored on
-- the latest tournament, so the Dive's colour filter matches the sideboard rates it sits next to.
--
-- A deck plays a colour if any mainboard spell strictly needs it (int_card_colors.cast_colors).
-- Ignored: hybrid symbols (Manamorphose {R/G} fits a mono-red deck), cards with a land face
-- (off-colour decks play MDFCs like Witch Enchanter as lands), and cards missing from the seed.
-- share_<c> = decks playing colour c / the archetype's decks in the window
-- colors    = WUBRG string of the colours with share >= {{ var('archetype_color_min_share', 0.5) }}
--             (a splash played by a minority of lists doesn't count); '' = colourless
with bounds as (
    select max(start_at) - to_days({{ var('sideboard_window_days', 90) }}) as window_start
    from {{ ref('int_tournaments') }}
),

decks as (
    select d.tournament_id, d.player_key, d.archetype
    from {{ ref('int_deck_archetypes') }} as d
    cross join bounds as b
    where d.start_at >= b.window_start and d.archetype <> 'Unknown'
),

deck_needs as (
    -- every colour each deck's mainboard spells need, as one string ('' if none)
    select
        k.tournament_id,
        k.player_key,
        k.archetype,
        coalesce(string_agg(c.cast_colors, ''), '') as need
    from decks as k
    left join {{ ref('int_decklists') }} as l
        on l.tournament_id = k.tournament_id
        and l.player_key = k.player_key
        and l.board = 'main'
        and l.copies > 0
    left join {{ ref('int_card_colors') }} as c
        on c.card_key = l.card_key
        and not c.has_land_face
    group by k.tournament_id, k.player_key, k.archetype
),

shares as (
    select
        archetype,
        count(*)                                      as decks,
        avg(case when need like '%W%' then 1.0 else 0.0 end) as share_w,
        avg(case when need like '%U%' then 1.0 else 0.0 end) as share_u,
        avg(case when need like '%B%' then 1.0 else 0.0 end) as share_b,
        avg(case when need like '%R%' then 1.0 else 0.0 end) as share_r,
        avg(case when need like '%G%' then 1.0 else 0.0 end) as share_g
    from deck_needs
    group by archetype
)

select
    archetype,
    cast(decks as bigint) as decks,
    concat(
        case when share_w >= {{ var('archetype_color_min_share', 0.5) }} then 'W' else '' end,
        case when share_u >= {{ var('archetype_color_min_share', 0.5) }} then 'U' else '' end,
        case when share_b >= {{ var('archetype_color_min_share', 0.5) }} then 'B' else '' end,
        case when share_r >= {{ var('archetype_color_min_share', 0.5) }} then 'R' else '' end,
        case when share_g >= {{ var('archetype_color_min_share', 0.5) }} then 'G' else '' end
    ) as colors,
    share_w,
    share_u,
    share_b,
    share_r,
    share_g
from shares
