{% docs tournament_id %}
Tournament key, unique across sources: a TopDeck TID, or the file's path in the decklist cache
(`'<site>/<YYYY>/<MM>/<DD>/<slug>'`).
{% enddocs %}

{% docs player_key %}
Player key, unique within a tournament: the TopDeck user id when present, otherwise the display
name (always the display name in the decklist cache). Pairings use the same key.
{% enddocs %}

{% docs player_name %}
Player display name. Personal data: kept in the warehouse, never printed in public logs (D13).
{% enddocs %}

{% docs result %}
Match result from this row's player's seat: `W`, `L` or `D`. Every match appears twice (once per
seat), so wins and losses mirror exactly.
{% enddocs %}

{% docs source_system %}
Ingest system the row came from: `topdeck` (TopDeck API) or `decklistcache` (MTGODecklistCache).
{% enddocs %}

{% docs site %}
Where the event was published: `topdeck.gg`, `melee.gg`, `mtgo.com`, `GetPaird`, `CardsRealm`.
{% enddocs %}

{% docs platform %}
`paper` or `mtgo`. MTGO publishes only top-32 Challenge lists and top-8 brackets (D17).
{% enddocs %}

{% docs event_type %}
`paper` for paper events; for MTGO, from the event name: `league` (5-0 decks only), `challenge`,
`preliminary`, `qualifier`, `showcase` or `other`.
{% enddocs %}

{% docs start_week %}
Monday of the tournament's ISO week.
{% enddocs %}

{% docs card_key %}
Card join key: lower-cased, trimmed name of the front face (`'A // B'` → `'a'`), so DFC and split
cards match the archetype rules and the banlist.
{% enddocs %}

{% docs archetype %}
Archetype from `seeds/archetype_rules.csv` (D05/D16): the lowest-priority archetype with a fully
matched rule variant, else `Unknown`.
{% enddocs %}

{% docs is_top_cut %}
True for elimination rounds (Quarterfinals / Semifinals / Finals / "Top 8"); false for Swiss.
{% enddocs %}

{% docs share_weighted %}
Weighted share (D19): each event counts for at most `field_event_cap` decks and each week for at
most `field_week_cap`, so one giant event or busy week can't dominate.
{% enddocs %}
