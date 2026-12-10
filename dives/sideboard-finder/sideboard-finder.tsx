// Modern Sideboard Finder (D26): pick an archetype to see what its players board (play rate,
// copies, recent trend) and, against a chosen opponent, which sideboard cards go with better
// results. Reads marts.sideboard_cards and marts.sideboard_matchup_lift; windows and minimum
// sample sizes are set by the pipeline (metalytics build --var ...), not here. Archetypes the
// banlist killed (D20) are hidden as picks and opponents; the marts keep them as history.
// The lift view is CORRELATION, NOT CAUSE (see D26): it lists candidates to test, not proof.
// Data provided by TopDeck.gg; Melee.gg & MTGO via MTGODecklistCache.
//
// Contract notes (MotherDuck agent-skills, 2026-11): default export, useSQLQuery from
// @motherduck/react-sql-query, lucide-react, static Tailwind, inline-style theme.
// Every query is fully qualified and is also executed by tests/test_dives.py against the fixture
// warehouse; keep interpolations to q(current) and q(opponent) so that test can render them.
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

  const cards = useSQLQuery(`
    SELECT card_name, decks, decks_with_card, play_rate, avg_copies, play_rate_recent, play_rate_change
    FROM "metalytics"."marts"."sideboard_cards"
    WHERE archetype = ${q(current)}
    ORDER BY play_rate DESC, card_name
    LIMIT 40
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
          <Picker theme={theme} label="Your archetype" value={current} options={archetypeOptions} onChange={setArchetype} />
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
                  <th className="py-1 text-left font-normal">Play rate</th>
                  <th className="py-1 text-right font-normal">Copies</th>
                  <th className="py-1 pl-3 text-left font-normal">Last 28 days</th>
                </tr>
              </thead>
              <tbody>
                {cardRows.map((r) => (
                  <tr key={r.card_name} className="border-t" style={{ borderColor: theme.grid }}>
                    <td className="py-1 pr-2">{r.card_name}</td>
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
        Data provided by TopDeck.gg (https://topdeck.gg); Melee.gg &amp; MTGO via MTGODecklistCache (https://github.com/Jiliac/MTGODecklistCache).
      </footer>
    </div>
  );
}
