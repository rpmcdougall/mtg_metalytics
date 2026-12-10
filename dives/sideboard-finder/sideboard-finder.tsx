// Modern Sideboard Finder (D26): pick an archetype to see what its players board (play rate,
// copies, recent trend) and, against a chosen opponent, which sideboard cards go with better
// results. Reads marts.sideboard_cards and marts.sideboard_matchup_lift; windows and minimum
// sample sizes are set by the pipeline (metalytics build --var ...), not here. Archetypes the
// banlist killed (D20) are hidden as picks and opponents; the marts keep them as history.
// The lift view is CORRELATION, NOT CAUSE (see D26): it lists candidates to test, not proof.
// Colour filter (D27): toggles start from marts.archetype_colors; "In your colours" lists
// field-wide sideboard cards whose int_card_colors needs fit the chosen colours.
// Data provided by TopDeck.gg; Melee.gg & MTGO via MTGODecklistCache; card colours from Scryfall.
//
// Contract notes (MotherDuck agent-skills, 2026-11): default export, useSQLQuery from
// @motherduck/react-sql-query, lucide-react, static Tailwind, inline-style theme.
// Every query is fully qualified and is also executed by tests/test_dives.py against the fixture
// warehouse; keep interpolations to q(current), q(opponent) and q(chosen) so it can render them.
import { useState } from "react";
import { useDiveState, useSQLQuery } from "@motherduck/react-sql-query";
import { Moon, Sun } from "lucide-react";

export const REQUIRED_DATABASES = [{ type: "database", path: "md:metalytics", alias: "metalytics" }];

const THEMES = {
  light: { canvas: "#f8f8f8", text: "#231f20", muted: "#6a6a6a", grid: "#e6e6e6", bar: "#0777b3", skeleton: "#e9e9e9", control: "#ffffff", border: "#d6d6d6", danger: "#bc1200", good: "#1a7f37", bad: "#bc1200" },
  dark: { canvas: "#15191e", text: "#eef1f4", muted: "#a3adb8", grid: "#2b333c", bar: "#5aa9e0", skeleton: "#252c34", control: "#1d232a", border: "#3a434d", danger: "#ff8a7a", good: "#4ac26b", bad: "#ff8a7a" },
};
type Theme = typeof THEMES.light;

const ALL = "All decks";
const AUTO = "auto"; // colour toggles follow the archetype until the viewer changes one
const COLORS: { c: string; name: string; fill: string; ink: string }[] = [
  { c: "W", name: "white", fill: "#f4ecc8", ink: "#3d3a2a" },
  { c: "U", name: "blue", fill: "#a9d3f2", ink: "#0b3552" },
  { c: "B", name: "black", fill: "#4b4548", ink: "#f4f1f2" },
  { c: "R", name: "red", fill: "#f2a58e", ink: "#5a1505" },
  { c: "G", name: "green", fill: "#9fd4a8", ink: "#0f3d18" },
];
const onlyWUBRG = (s: unknown): string => COLORS.map((x) => x.c).filter((c) => String(s ?? "").includes(c)).join("");
const N = (v: unknown): number => (v == null ? 0 : Number(v));
const q = (s: string): string => `'${String(s).replace(/'/g, "''")}'`; // SQL string literal
const pct = (v: unknown, d = 0): string => (v == null ? "–" : `${(100 * N(v)).toFixed(d)}%`);
const pts = (v: unknown): string => (v == null ? "–" : `${N(v) >= 0 ? "+" : ""}${(100 * N(v)).toFixed(1)}`);
const rowsOf = (query: { data?: unknown }): any[] => (Array.isArray(query.data) ? (query.data as any[]) : []);

function prefersDark(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-color-scheme: dark)").matches;
}

function Skeleton({ theme, height }: { theme: Theme; height: number }) {
  return <div className="animate-pulse rounded" style={{ height, background: theme.skeleton }} />;
}

function SectionState({ query, theme, height, empty, children }: {
  query: { isLoading?: boolean; isError?: boolean; error?: unknown; data?: unknown };
  theme: Theme; height: number; empty: string; children: React.ReactNode;
}) {
  if (query.isLoading) return <Skeleton theme={theme} height={height} />;
  if (query.isError) return <p role="alert" className="text-sm" style={{ color: theme.danger }}>Could not load: {String(query.error)}</p>;
  if (rowsOf(query).length === 0) return <p className="text-sm" style={{ color: theme.muted }}>{empty}</p>;
  return <>{children}</>;
}

function Picker({ theme, label, value, options, onChange }: {
  theme: Theme; label: string; value: string; options: { value: string; text: string }[]; onChange: (v: string) => void;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span>{label}</span>
      <select
        value={value} aria-label={label} onChange={(e) => onChange(e.target.value)}
        className="h-11 rounded border px-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
        style={{ background: theme.control, color: theme.text, borderColor: theme.border }}
      >
        {options.map((o) => <option key={o.value} value={o.value}>{o.text}</option>)}
      </select>
    </label>
  );
}

function Pips({ cast, hybrid }: { cast: unknown; hybrid: unknown }) {
  const need = onlyWUBRG(cast);
  const either = onlyWUBRG(hybrid);
  if (!need && !either) return <span className="text-xs opacity-70">any</span>;
  const pip = (c: string, key: string) => {
    const col = COLORS.find((x) => x.c === c)!;
    return (
      <span key={key} className="inline-flex h-4 w-4 items-center justify-center rounded-full text-[10px] font-semibold"
        style={{ background: col.fill, color: col.ink }} title={col.name}>{c}</span>
    );
  };
  return (
    <span className="inline-flex items-center gap-0.5">
      {need.split("").map((c) => pip(c, `n${c}`))}
      {either && <span className="inline-flex items-center gap-0.5" title="hybrid: either colour">({either.split("").map((c) => pip(c, `h${c}`))})</span>}
    </span>
  );
}

function RateBar({ theme, value }: { theme: Theme; value: unknown }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-16 rounded" style={{ background: theme.grid }}>
        <div className="h-2 rounded" style={{ width: `${Math.min(100, 100 * N(value))}%`, background: theme.bar }} />
      </div>
      <span className="tabular-nums">{pct(value)}</span>
    </div>
  );
}

function Trend({ theme, change }: { theme: Theme; change: unknown }) {
  if (change == null) return <span style={{ color: theme.muted }}>new</span>;
  const c = N(change);
  if (Math.abs(c) < 0.02) return <span style={{ color: theme.muted }}>steady</span>;
  return <span style={{ color: c > 0 ? theme.good : theme.bad }}>{c > 0 ? "▲" : "▼"} {pts(c)} pts</span>;
}

export default function SideboardFinder() {
  const [dark, setDark] = useState<boolean>(prefersDark());
  const theme = dark ? THEMES.dark : THEMES.light;
  const [archetype, setArchetype] = useDiveState<string>("archetype", "");
  const [opponentPick, setOpponent] = useDiveState<string>("opponent", "");
  const [colorsPick, setColors] = useDiveState<string>("colors", AUTO);

  const archetypes = useSQLQuery(`
    SELECT c.archetype, max(c.decks) AS decks, any_value(s.name_status) AS name_status
    FROM "metalytics"."marts"."sideboard_cards" AS c
    LEFT JOIN "metalytics"."intermediate"."int_archetype_status" AS s USING (archetype)
    WHERE c.archetype <> 'All decks' AND NOT coalesce(s.is_dead, false) -- banned out (D20)
    GROUP BY c.archetype
    ORDER BY decks DESC
  `);
  const archetypeRows = rowsOf(archetypes);
  const current = archetype || String(archetypeRows[0]?.archetype ?? ALL);
  const isAll = current === ALL;
  const pickArchetype = (a: string) => { setArchetype(a); setColors(AUTO); };

  const archetypeColors = useSQLQuery(`
    SELECT colors, decks
    FROM "metalytics"."marts"."archetype_colors"
    WHERE archetype = ${q(current)}
  `);
  const ownColors = onlyWUBRG(rowsOf(archetypeColors)[0]?.colors);
  const chosen = colorsPick === AUTO ? ownColors : onlyWUBRG(colorsPick);
  const toggle = (c: string) =>
    setColors(onlyWUBRG(chosen.includes(c) ? chosen.replace(c, "") : chosen + c) || "none");

  const cards = useSQLQuery(`
    SELECT s.card_name, s.decks, s.decks_with_card, s.play_rate, s.avg_copies, s.play_rate_recent,
      s.play_rate_change, c.cast_colors, c.hybrid_colors
    FROM "metalytics"."marts"."sideboard_cards" AS s
    LEFT JOIN "metalytics"."intermediate"."int_card_colors" AS c USING (card_key)
    WHERE s.archetype = ${q(current)}
    ORDER BY s.play_rate DESC, s.card_name
    LIMIT 40
  `);

  // Field-wide sideboard cards a deck in the chosen colours can cast (D27). translate() deletes
  // the chosen letters: strict needs must vanish entirely; a hybrid card needs one letter to.
  const fits = useSQLQuery(`
    SELECT a.card_name, a.play_rate, a.play_rate_change, c.cast_colors, c.hybrid_colors,
      mine.play_rate AS my_play_rate
    FROM "metalytics"."marts"."sideboard_cards" AS a
    JOIN "metalytics"."intermediate"."int_card_colors" AS c USING (card_key)
    LEFT JOIN "metalytics"."marts"."sideboard_cards" AS mine
      ON mine.archetype = ${q(current)} AND mine.card_key = a.card_key
    WHERE a.archetype = 'All decks'
      AND translate(c.cast_colors, ${q(chosen)}, '') = ''
      AND (c.hybrid_colors = '' OR translate(c.hybrid_colors, ${q(chosen)}, '') <> c.hybrid_colors)
    ORDER BY a.play_rate DESC, a.card_name
    LIMIT 30
  `);

  const opponents = useSQLQuery(`
    SELECT l.opponent_archetype, max(l.matches_with + l.matches_without) AS matches, count(*) AS cards
    FROM "metalytics"."marts"."sideboard_matchup_lift" AS l
    LEFT JOIN "metalytics"."intermediate"."int_archetype_status" AS s ON s.archetype = l.opponent_archetype
    WHERE l.archetype = ${q(current)} AND NOT coalesce(s.is_dead, false) -- banned out (D20)
    GROUP BY l.opponent_archetype
    ORDER BY matches DESC
  `);
  const opponentRows = rowsOf(opponents);
  const opponent = opponentRows.some((r) => r.opponent_archetype === opponentPick)
    ? opponentPick
    : String(opponentRows[0]?.opponent_archetype ?? "");

  const lift = useSQLQuery(`
    SELECT card_name, matches_with, matches_without, win_rate_with, win_rate_without, lift, lift_lb, lift_ub
    FROM "metalytics"."marts"."sideboard_matchup_lift"
    WHERE archetype = ${q(current)} AND opponent_archetype = ${q(opponent)}
    ORDER BY lift_lb DESC, card_name
    LIMIT 25
  `);

  const rising = useSQLQuery(`
    SELECT card_name, play_rate, play_rate_recent, play_rate_change
    FROM "metalytics"."marts"."sideboard_cards"
    WHERE archetype = 'All decks' AND play_rate_change IS NOT NULL
    ORDER BY play_rate_change DESC, card_name
    LIMIT 12
  `);

  const cardRows = rowsOf(cards);
  const decks = N(cardRows[0]?.decks);
  const archetypeOptions = [
    ...archetypeRows.map((r) => ({
      value: String(r.archetype),
      text: `${r.archetype}${r.name_status === "likely" ? "?" : ""} (${N(r.decks)} decks)`,
    })),
    { value: ALL, text: "All decks (field-wide)" },
  ];

  return (
    <div className="min-h-screen px-4 py-6 sm:px-6" style={{ background: theme.canvas, color: theme.text }}>
      <header className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Modern Sideboard Finder</h1>
          <p className="mt-1 text-sm" style={{ color: theme.muted }}>
            What each archetype boards, what's trending, and which cards go with better results against an opponent.
          </p>
        </div>
        <button
          onClick={() => setDark(!dark)} aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
          className="inline-flex h-11 w-11 items-center justify-center rounded border focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
          style={{ background: theme.control, color: theme.text, borderColor: theme.border }}
        >
          {dark ? <Sun size={18} /> : <Moon size={18} />}
        </button>
      </header>

      <section aria-label="Choose an archetype" className="mt-6 max-w-md">
        <SectionState query={archetypes} theme={theme} height={64} empty="No sideboard data yet.">
          <Picker theme={theme} label="Your archetype" value={current} options={archetypeOptions} onChange={pickArchetype} />
          <p className="mt-1 text-xs" style={{ color: theme.muted }}>A ? marks a likely archetype name, not yet confirmed.</p>
        </SectionState>
      </section>

      <section aria-label="What it boards" className="mt-6">
        <h2 className="mb-2 text-sm font-semibold">
          What {isAll ? "the field" : current} boards {decks ? `(${decks} decks, last 90 days)` : ""}
        </h2>
        <SectionState query={cards} theme={theme} height={280} empty="No sideboard cards for this archetype.">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr style={{ color: theme.muted }}>
                  <th className="py-1 text-left font-normal">Card</th>
                  <th className="py-1 text-left font-normal">Needs</th>
                  <th className="py-1 text-left font-normal">Play rate</th>
                  <th className="py-1 text-right font-normal">Copies</th>
                  <th className="py-1 pl-3 text-left font-normal">Last 28 days</th>
                </tr>
              </thead>
              <tbody>
                {cardRows.map((r) => (
                  <tr key={r.card_name} className="border-t" style={{ borderColor: theme.grid }}>
                    <td className="py-1 pr-2">{r.card_name}</td>
                    <td className="py-1 pr-2"><Pips cast={r.cast_colors} hybrid={r.hybrid_colors} /></td>
                    <td className="py-1"><RateBar theme={theme} value={r.play_rate} /></td>
                    <td className="py-1 text-right tabular-nums">{N(r.avg_copies).toFixed(1)}</td>
                    <td className="py-1 pl-3"><Trend theme={theme} change={r.play_rate_change} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionState>
      </section>

      <section aria-label="In your colours" className="mt-8">
        <h2 className="mb-2 text-sm font-semibold">In your colours: what the whole field boards</h2>
        <div role="group" aria-label="Colours" className="flex flex-wrap items-center gap-2">
          {COLORS.map((x) => {
            const on = chosen.includes(x.c);
            return (
              <button
                key={x.c} onClick={() => toggle(x.c)} aria-pressed={on} aria-label={`${x.name}${on ? " (on)" : ""}`}
                className="h-11 w-11 rounded-full border-2 text-sm font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
                style={{ background: on ? x.fill : theme.control, color: on ? x.ink : theme.muted, borderColor: on ? x.ink : theme.border }}
              >
                {x.c}
              </button>
            );
          })}
          {colorsPick !== AUTO && !isAll && (
            <button onClick={() => setColors(AUTO)} className="h-11 rounded border px-3 text-sm" style={{ background: theme.control, color: theme.text, borderColor: theme.border }}>
              Reset to {current}'s colours
            </button>
          )}
        </div>
        <p className="mt-1 text-xs" style={{ color: theme.muted }}>
          {isAll ? "Pick colours." : `${current} plays ${ownColors || "colourless"} (colours at least half its lists need).`}{" "}
          Colourless and Phyrexian-mana cards always fit; hybrid cards need one of their colours.
        </p>
        <div className="mt-3">
          <SectionState query={fits} theme={theme} height={240} empty="No sideboard cards fit these colours.">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr style={{ color: theme.muted }}>
                    <th className="py-1 text-left font-normal">Card</th>
                    <th className="py-1 text-left font-normal">Needs</th>
                    <th className="py-1 text-left font-normal">Field play rate</th>
                    {!isAll && <th className="py-1 pl-3 text-right font-normal">{current} boards it</th>}
                  </tr>
                </thead>
                <tbody>
                  {rowsOf(fits).map((r) => (
                    <tr key={r.card_name} className="border-t" style={{ borderColor: theme.grid }}>
                      <td className="py-1 pr-2">{r.card_name}</td>
                      <td className="py-1 pr-2"><Pips cast={r.cast_colors} hybrid={r.hybrid_colors} /></td>
                      <td className="py-1"><RateBar theme={theme} value={r.play_rate} /></td>
                      {!isAll && (
                        <td className="py-1 pl-3 text-right tabular-nums" style={{ color: r.my_play_rate == null ? theme.good : theme.text }}>
                          {r.my_play_rate == null ? "no: candidate" : pct(r.my_play_rate)}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </SectionState>
        </div>
      </section>

      {!isAll && (
        <section aria-label="Answers against an opponent" className="mt-8">
          <h2 className="mb-2 text-sm font-semibold">Answer candidates against an opponent</h2>
          <SectionState query={opponents} theme={theme} height={64} empty="Not enough matches with and without each card yet.">
            <div className="max-w-md">
              <Picker
                theme={theme} label="Opponent" value={opponent} onChange={setOpponent}
                options={opponentRows.map((r) => ({ value: String(r.opponent_archetype), text: `${r.opponent_archetype} (${N(r.matches)} matches)` }))}
              />
            </div>
            <div className="mt-3">
              <SectionState query={lift} theme={theme} height={240} empty="No cards with enough matches against this opponent.">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr style={{ color: theme.muted }}>
                        <th className="py-1 text-left font-normal">Card in sideboard</th>
                        <th className="py-1 text-right font-normal">Win % with</th>
                        <th className="py-1 text-right font-normal">without</th>
                        <th className="py-1 text-right font-normal">Lift (95% CI), pts</th>
                        <th className="py-1 text-right font-normal">Matches</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rowsOf(lift).map((r) => (
                        <tr key={r.card_name} className="border-t" style={{ borderColor: theme.grid }}>
                          <td className="py-1 pr-2">{r.card_name}</td>
                          <td className="py-1 text-right tabular-nums">{pct(r.win_rate_with, 1)}</td>
                          <td className="py-1 text-right tabular-nums">{pct(r.win_rate_without, 1)}</td>
                          <td className="py-1 text-right tabular-nums" style={{ color: N(r.lift_lb) > 0 ? theme.good : theme.text }}>
                            {pts(r.lift)} ({pts(r.lift_lb)} to {pts(r.lift_ub)})
                          </td>
                          <td className="py-1 text-right tabular-nums">{N(r.matches_with)} / {N(r.matches_without)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="mt-2 text-xs" style={{ color: theme.muted }}>
                  Correlation, not cause: lists that board a card also differ in pilot, era and the rest of the 75, and with
                  this many comparisons about half the green rows are chance. Treat these as candidates to test. Last 180 days;
                  each side needs 20+ matches.
                </p>
              </SectionState>
            </div>
          </SectionState>
        </section>
      )}

      <section aria-label="Rising across the field" className="mt-8">
        <h2 className="mb-2 text-sm font-semibold">Rising across the field (last 28 days vs the rest of the 90-day window)</h2>
        <SectionState query={rising} theme={theme} height={200} empty="No trend data yet.">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr style={{ color: theme.muted }}>
                  <th className="py-1 text-left font-normal">Card</th>
                  <th className="py-1 text-left font-normal">Now</th>
                  <th className="py-1 pl-3 text-left font-normal">Change</th>
                </tr>
              </thead>
              <tbody>
                {rowsOf(rising).map((r) => (
                  <tr key={r.card_name} className="border-t" style={{ borderColor: theme.grid }}>
                    <td className="py-1 pr-2">{r.card_name}</td>
                    <td className="py-1"><RateBar theme={theme} value={r.play_rate_recent} /></td>
                    <td className="py-1 pl-3"><Trend theme={theme} change={r.play_rate_change} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionState>
      </section>

      <footer className="mt-10 text-xs" style={{ color: theme.muted }}>
        Data provided by TopDeck.gg (https://topdeck.gg); Melee.gg &amp; MTGO via MTGODecklistCache (https://github.com/Jiliac/MTGODecklistCache); card colours from Scryfall (https://scryfall.com).
      </footer>
    </div>
  );
}
