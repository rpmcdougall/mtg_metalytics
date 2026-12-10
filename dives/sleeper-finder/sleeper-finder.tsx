// Modern Sleeper Finder: lower-tier archetypes (rare, faded or rising) that are well positioned
// against the top decks. Reads the metalytics marts (D17-D22); labels are re-derived here from
// marts.sleeper_score columns so the thresholds are live filters (owner request, Phase 4).
// Field window, matchup window and the paper/MTGO field are set by the pipeline (metalytics build
// --var ...), not here. Data provided by TopDeck.gg; Melee.gg & MTGO via MTGODecklistCache.
//
// Contract notes (MotherDuck agent-skills, 2026-11): default export, useSQLQuery from
// @motherduck/react-sql-query, recharts / lucide-react, static Tailwind, inline-style theme.
// Every query is fully qualified and is also executed by tests/test_dives.py against the fixture
// warehouse; keep interpolations to num(...) and q(...) so that test can render them.
import { useMemo, useState } from "react";
import { useDiveState, useSQLQuery } from "@motherduck/react-sql-query";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Moon, RotateCcw, Sun } from "lucide-react";

export const REQUIRED_DATABASES = [{ type: "database", path: "md:metalytics", alias: "metalytics" }];

const THEMES = {
  light: { canvas: "#f8f8f8", text: "#231f20", muted: "#6a6a6a", grid: "#e6e6e6", paper: "#0777b3", mtgo: "#c26a00", skeleton: "#e9e9e9", control: "#ffffff", border: "#d6d6d6", danger: "#bc1200", good: "#1a7f37", warn: "#9a6700" },
  dark: { canvas: "#15191e", text: "#eef1f4", muted: "#a3adb8", grid: "#2b333c", paper: "#5aa9e0", mtgo: "#f0a040", skeleton: "#252c34", control: "#1d232a", border: "#3a434d", danger: "#ff8a7a", good: "#4ac26b", warn: "#d4a72c" },
};
type Theme = typeof THEMES.light;

// Defaults mirror config.DEFAULT_VARS (D18, D21); filters start here and survive refresh / shared links.
const DEFAULTS = { rareMax: 0.03, fadedPeak: 0.05, fadedNow: 0.02, risingMax: 0.05, risingGrowth: 1.5, minEv: 0.52, minLb: 0.5 };
type Thresholds = typeof DEFAULTS;

const N = (v: unknown): number => (v == null ? 0 : Number(v));
const num = (v: unknown): string => String(Number(v)); // numbers only, never raw text, into SQL
const q = (s: string): string => `'${String(s).replace(/'/g, "''")}'`; // SQL string literal
const pct = (v: unknown, d = 1): string => (v == null ? "–" : `${(100 * N(v)).toFixed(d)}%`);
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

function Control({ theme, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & { theme: Theme }) {
  return (
    <button
      {...props}
      className="inline-flex h-11 items-center gap-2 rounded border px-3 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:opacity-50"
      style={{ background: theme.control, color: theme.text, borderColor: theme.border }}
    />
  );
}

function Slider({ theme, label, value, min, max, step, format, onChange }: {
  theme: Theme; label: string; value: number; min: number; max: number; step: number;
  format: (v: number) => string; onChange: (v: number) => void;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span>
        {label}: <strong className="tabular-nums">{format(value)}</strong>
      </span>
      <input
        type="range" min={min} max={max} step={step} value={value} aria-label={label}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-11 w-full" style={{ accentColor: theme.paper }}
      />
    </label>
  );
}

const LABEL_ORDER: Record<string, number> = { Faded: 0, Rising: 1, "Rare & strong": 2 };

export default function SleeperFinder() {
  const [dark, setDark] = useState<boolean>(prefersDark());
  const theme = dark ? THEMES.dark : THEMES.light;
  const [t, setT] = useDiveState<Thresholds>("thresholds", DEFAULTS);
  const [showTop, setShowTop] = useDiveState<boolean>("showTop", false);
  const [selected, setSelected] = useDiveState<string>("archetype", "");
  const th: Thresholds = { ...DEFAULTS, ...(t ?? {}) };
  const setOne = (k: keyof Thresholds, v: number) => setT({ ...th, [k]: v });

  // Labels re-derived from sleeper_score with the filter thresholds (same rules as the mart, D21).
  const sleepers = useSQLQuery(`
    WITH s AS (
      SELECT *,
        NOT is_top_n
          AND coalesce(coverage_top6, 0) >= 0.5
          AND ((ev_top6 >= ${num(th.minEv)} AND ev_top6_lb > ${num(th.minLb)})
            OR (ev_proj_top6 >= ${num(th.minEv)} AND ev_proj_top6_lb > ${num(th.minLb)})) AS positioned
      FROM "metalytics"."marts"."sleeper_score"
      WHERE archetype <> 'Unknown'
    )
    SELECT archetype, decks, share, peak_share, strftime(peak_month, '%b %Y') AS peak_month,
      share_growth, ev_top6, ev_top6_lb, ev_top6_ub, ev_proj_top6, banned_card_pct, is_top_n, name_status,
      CASE
        WHEN NOT positioned THEN NULL
        WHEN coalesce(peak_share, 0) >= ${num(th.fadedPeak)} AND share < ${num(th.fadedNow)} THEN 'Faded'
        WHEN share < ${num(th.risingMax)} AND share_prior IS NOT NULL
          AND (share_growth >= ${num(th.risingGrowth)} OR (share_prior = 0 AND share_recent > 0)) THEN 'Rising'
        WHEN share < ${num(th.rareMax)} THEN 'Rare & strong'
      END AS label
    FROM s
    ORDER BY ev_top6_lb DESC
  `);

  const meta = useSQLQuery(`
    SELECT
      (SELECT strftime(max(start_at), '%Y-%m-%d') FROM "metalytics"."intermediate"."int_tournaments") AS as_of,
      (SELECT any_value(field_platform) FROM "metalytics"."marts"."sleeper_score") AS field_platform,
      (SELECT bool_or(post_ban_field) FROM "metalytics"."marts"."sleeper_score") AS post_ban,
      (SELECT string_agg(archetype, ', ') FROM "metalytics"."intermediate"."int_archetype_status" WHERE is_dead) AS dead
  `);

  const allRows = rowsOf(sleepers);
  const sorted = useMemo(
    () => [...allRows].sort((a, b) => (LABEL_ORDER[a.label] ?? 9) - (LABEL_ORDER[b.label] ?? 9) || N(b.ev_top6_lb) - N(a.ev_top6_lb)),
    [sleepers.data],
  );
  const tableRows = sorted.filter((r) => showTop || !r.is_top_n);
  const labelled = sorted.filter((r) => r.label);
  const current = selected || labelled[0]?.archetype || sorted[0]?.archetype || "";

  const trend = useSQLQuery(`
    SELECT strftime(month, '%Y-%m') AS month,
      max(share) FILTER (WHERE platform = 'paper') AS paper,
      max(share) FILTER (WHERE platform = 'mtgo') AS mtgo
    FROM "metalytics"."marts"."meta_share_monthly"
    WHERE archetype = ${q(current)} AND is_reliable AND platform IN ('paper', 'mtgo')
    GROUP BY month ORDER BY month
  `);

  const matchups = useSQLQuery(`
    SELECT opponent_archetype, matches, win_rate, win_rate_shrunk, sqrt(win_rate_shrunk_var) AS se
    FROM "metalytics"."marts"."matchup_matrix"
    WHERE archetype = ${q(current)}
    ORDER BY matches DESC
    LIMIT 12
  `);

  const platforms = useSQLQuery(`
    SELECT archetype,
      max(share) FILTER (WHERE platform = 'paper') AS paper,
      max(share) FILTER (WHERE platform = 'mtgo') AS mtgo
    FROM "metalytics"."marts"."meta_share_by_platform"
    WHERE archetype <> 'Unknown' AND platform IN ('paper', 'mtgo')
    GROUP BY archetype
    ORDER BY greatest(coalesce(paper, 0), coalesce(mtgo, 0)) DESC
    LIMIT 12
  `);

  const m = rowsOf(meta)[0] ?? {};
  const trendData = rowsOf(trend).map((r) => ({ month: String(r.month), paper: r.paper == null ? null : 100 * N(r.paper), mtgo: r.mtgo == null ? null : 100 * N(r.mtgo) }));
  const platformData = rowsOf(platforms).map((r) => ({ archetype: String(r.archetype), paper: 100 * N(r.paper), mtgo: 100 * N(r.mtgo) }));

  return (
    <main className="min-h-screen p-4 md:p-6" style={{ background: theme.canvas, color: theme.text }}>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Modern Sleeper Finder</h1>
          <p className="text-sm" style={{ color: theme.muted }}>
            Lower-tier decks that are rare, faded or rising and beat the top decks
            {m.as_of ? ` · data as of ${m.as_of}` : ""}
            {m.field_platform ? ` · field: ${m.field_platform}` : ""}
            {m.post_ban && m.dead ? ` · post-ban, excludes ${m.dead}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Control theme={theme} aria-pressed={showTop} onClick={() => setShowTop(!showTop)}>
            {showTop ? "Hide top decks" : "Show top decks"}
          </Control>
          <Control theme={theme} aria-label={dark ? "Switch to light theme" : "Switch to dark theme"} onClick={() => setDark(!dark)}>
            {dark ? <Sun size={16} /> : <Moon size={16} />}
            <span className="sr-only md:not-sr-only">{dark ? "Light" : "Dark"}</span>
          </Control>
        </div>
      </header>

      <section aria-label="Thresholds" className="mt-6">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Label thresholds</h2>
          <Control theme={theme} onClick={() => setT(DEFAULTS)}>
            <RotateCcw size={16} /> Defaults
          </Control>
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Slider theme={theme} label="Rare: share below" value={th.rareMax} min={0.005} max={0.08} step={0.005} format={(v) => pct(v, 1)} onChange={(v) => setOne("rareMax", v)} />
          <Slider theme={theme} label="Faded: peak at least" value={th.fadedPeak} min={0.02} max={0.15} step={0.005} format={(v) => pct(v, 1)} onChange={(v) => setOne("fadedPeak", v)} />
          <Slider theme={theme} label="Faded: now below" value={th.fadedNow} min={0.005} max={0.05} step={0.005} format={(v) => pct(v, 1)} onChange={(v) => setOne("fadedNow", v)} />
          <Slider theme={theme} label="Rising: growth at least" value={th.risingGrowth} min={1.1} max={4} step={0.1} format={(v) => `${v.toFixed(1)}x`} onChange={(v) => setOne("risingGrowth", v)} />
          <Slider theme={theme} label="Rising: share below" value={th.risingMax} min={0.01} max={0.1} step={0.005} format={(v) => pct(v, 1)} onChange={(v) => setOne("risingMax", v)} />
          <Slider theme={theme} label="Win rate vs top decks at least" value={th.minEv} min={0.5} max={0.6} step={0.005} format={(v) => pct(v, 1)} onChange={(v) => setOne("minEv", v)} />
          <Slider theme={theme} label="95% lower bound above" value={th.minLb} min={0.45} max={0.55} step={0.005} format={(v) => pct(v, 1)} onChange={(v) => setOne("minLb", v)} />
        </div>
        <p className="mt-2 text-xs" style={{ color: theme.muted }}>
          Lower the 95% lower bound below 50% to see a watchlist of promising but unproven decks. Field and matchup windows and the
          paper/MTGO field are pipeline settings (metalytics build --var), not filters.
        </p>
      </section>

      <section aria-label="Sleepers" className="mt-6">
        <h2 className="mb-2 text-sm font-semibold">
          Archetypes vs the top decks ({labelled.length} labelled)
        </h2>
        <SectionState query={sleepers} theme={theme} height={280} empty="No archetypes in the current field.">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr style={{ color: theme.muted }}>
                  <th className="py-1 text-left font-normal">Archetype</th>
                  <th className="py-1 text-right font-normal">Share</th>
                  <th className="py-1 text-right font-normal">Peak</th>
                  <th className="py-1 text-right font-normal">vs top (95% CI)</th>
                  <th className="py-1 text-right font-normal">vs projected</th>
                  <th className="py-1 pl-2 text-left font-normal">Label</th>
                </tr>
              </thead>
              <tbody>
                {tableRows.map((r) => (
                  <tr
                    key={r.archetype}
                    className="cursor-pointer border-t"
                    style={{ borderColor: theme.grid, fontWeight: r.archetype === current ? 600 : 400 }}
                    onClick={() => setSelected(String(r.archetype))}
                  >
                    <td className="py-1 pr-2">{r.archetype}{r.name_status === "likely" ? <span title="Likely name, not yet confirmed" style={{ color: theme.muted }}>?</span> : ""}</td>
                    <td className="py-1 text-right tabular-nums">{pct(r.share)}</td>
                    <td className="py-1 text-right tabular-nums">{r.peak_share == null ? "–" : `${pct(r.peak_share, 0)} ${r.peak_month ?? ""}`}</td>
                    <td className="py-1 text-right tabular-nums">{pct(r.ev_top6)} ({pct(r.ev_top6_lb)}–{pct(r.ev_top6_ub)})</td>
                    <td className="py-1 text-right tabular-nums">{pct(r.ev_proj_top6)}</td>
                    <td className="py-1 pl-2">
                      {r.label ? <span style={{ color: theme.good }}>● {r.label}{r.label === "Rising" && r.share_growth ? ` x${N(r.share_growth).toFixed(1)}` : ""}</span> : r.is_top_n ? <span style={{ color: theme.muted }}>top deck</span> : ""}
                      {N(r.banned_card_pct) >= 0.25 ? <span style={{ color: theme.warn }}> ⚠ {pct(r.banned_card_pct, 0)} ran a banned card</span> : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs" style={{ color: theme.muted }}>Click an archetype to see its trend and matchups below. A ? marks a likely archetype name, not yet confirmed.</p>
        </SectionState>
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section aria-label="Share trend">
          <h2 className="mb-2 text-sm font-semibold">{current || "Archetype"}: monthly share (%)</h2>
          <SectionState query={trend} theme={theme} height={240} empty="No reliable months for this archetype.">
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={trendData} margin={{ left: 4, right: 8, top: 8, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={theme.grid} />
                <XAxis dataKey="month" fontSize={11} stroke={theme.muted} minTickGap={16} />
                <YAxis fontSize={11} stroke={theme.muted} width={36} tickFormatter={(v) => `${N(v).toFixed(0)}`} />
                <Tooltip formatter={(v) => `${N(v).toFixed(1)}%`} contentStyle={{ background: theme.control, borderColor: theme.border, color: theme.text }} />
                <Legend />
                <Line type="linear" dataKey="paper" name="Paper" stroke={theme.paper} strokeWidth={2} dot={false} connectNulls />
                <Line type="linear" dataKey="mtgo" name="MTGO top 32" stroke={theme.mtgo} strokeWidth={2} dot={false} connectNulls strokeDasharray="4 3" />
              </LineChart>
            </ResponsiveContainer>
          </SectionState>
        </section>

        <section aria-label="Matchups">
          <h2 className="mb-2 text-sm font-semibold">{current || "Archetype"}: matchups (shrunk win rate ± 1 SE)</h2>
          <SectionState query={matchups} theme={theme} height={240} empty="No matchup data for this archetype.">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr style={{ color: theme.muted }}>
                    <th className="py-1 text-left font-normal">Opponent</th>
                    <th className="py-1 text-right font-normal">Matches</th>
                    <th className="py-1 text-right font-normal">Raw</th>
                    <th className="py-1 text-right font-normal">Shrunk</th>
                  </tr>
                </thead>
                <tbody>
                  {rowsOf(matchups).map((r) => (
                    <tr key={r.opponent_archetype} className="border-t" style={{ borderColor: theme.grid }}>
                      <td className="py-1 pr-2">{r.opponent_archetype}</td>
                      <td className="py-1 text-right tabular-nums">{N(r.matches).toLocaleString()}</td>
                      <td className="py-1 text-right tabular-nums">{pct(r.win_rate)}</td>
                      <td className="py-1 text-right tabular-nums" style={{ color: N(r.win_rate_shrunk) >= 0.5 ? theme.good : theme.danger }}>
                        {pct(r.win_rate_shrunk)} ± {pct(r.se)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </SectionState>
        </section>
      </div>

      <section aria-label="Paper vs MTGO share" className="mt-6">
        <h2 className="mb-2 text-sm font-semibold">Share by platform, current field (%): MTGO lists are top-32 only, so they skew to winners</h2>
        <SectionState query={platforms} theme={theme} height={320} empty="No platform data.">
          <ResponsiveContainer width="100%" height={320}>
            <BarChart data={platformData} layout="vertical" margin={{ left: 8, right: 8, top: 8, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={theme.grid} />
              <XAxis type="number" fontSize={11} stroke={theme.muted} tickFormatter={(v) => `${N(v).toFixed(0)}`} />
              <YAxis type="category" dataKey="archetype" fontSize={11} stroke={theme.muted} width={130} />
              <Tooltip formatter={(v) => `${N(v).toFixed(1)}%`} contentStyle={{ background: theme.control, borderColor: theme.border, color: theme.text }} />
              <Legend />
              <Bar dataKey="paper" name="Paper" fill={theme.paper} />
              <Bar dataKey="mtgo" name="MTGO top 32" fill={theme.mtgo} />
            </BarChart>
          </ResponsiveContainer>
        </SectionState>
      </section>

      <footer className="mt-8 text-xs" style={{ color: theme.muted }}>
        Data provided by TopDeck.gg (https://topdeck.gg); Melee.gg &amp; MTGO via MTGODecklistCache (https://github.com/Jiliac/MTGODecklistCache).
        Personal, non-commercial analysis.
      </footer>
    </main>
  );
}
