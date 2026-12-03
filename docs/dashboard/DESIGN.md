# Cafe CCTV Analytics — Dashboard Design

Status: design input for the plan (2026-12-03). Owner approval of the plan is still pending.
Reference mock: `mock.html` (open in a browser; dark by default, "Theme" button toggles light).
Sample data: `sample-data.json` (made by `gen-sample.mjs`; fake but shaped like the real export).
Screenshots: `shot-desktop-dark.png`, `shot-desktop-light.png`, `shot-phone-dark.png`.

## 1. Direction

**"Control-room calm."** One day at one cafe, read at a glance. Monochrome shadcn neutral UI so the
annotated CCTV footage and one warm amber data colour do all the talking. It must read in a single
screenshot and in a 10–20 s recording, so the top of the page (video + KPIs) is the "money shot".

Why, from research:
- Retail/occupancy products (Density Atlas, Juniper Mist, Verkada, V-Count) all centre on the same
  four things: hourly traffic, dwell time, occupancy by zone over time, and peak times. We show exactly
  those, nothing more. Density uses explicit metric names (Occupancy, Utilization, Dwell) and 15-minute
  slots; we copy both. Sources: density.io/blog/atlas-heatmaps-observations-reporting,
  juniper.net (Mist "Engagement Analytics": dwell buckets with hover values), verkada.com retail analytics.
- Honest numbers: retail-analytics guides warn that door-count accuracy says nothing about dwell
  accuracy, and that dwell needs a stated threshold. So: unique customers carry an "≈" marker, the
  footer states the seated threshold and the model stack, and a line says no faces are stored.
- Long dwell isn't automatically good (queues). We split dwell by "sat at a table" vs "didn't sit",
  which also tells the takeaway story without extra charts.
- shadcn charts theme through `--chart-*` CSS variables in OKLCH; we only override those plus a
  heat ramp. Source: ui.shadcn.com/docs/components/chart, ui.shadcn.com/docs/theming.

Not doing (on purpose): sidebar nav (one page, one day), date pickers, filters, multi-camera,
login, settings. A sidebar from the dashboard-01 block makes it look like a template; skip it.

## 2. Page structure (single page, top to bottom)

Desktop grid: 12 columns, 16px gap, max-width 1400px, 24px side padding.

| # | Section | Span | Content |
|---|---------|------|---------|
| 0 | Header (64px) | full | Logo mark, "Cafe CCTV Analytics", mono badge `cam-01 · 2026-11-28 · 08:00–20:00`, footage licence badge, theme toggle, GitHub link |
| 1 | Annotated footage | 7 | `<video autoplay muted loop playsinline>` of the pipeline's annotated MP4 in a 16:9 rounded frame. OSD overlays: `● CAM-01` top-left (red dot blinks), clock top-right from `meta.video.clock_start + currentTime`. Under it a row of 4 live counters (In store now, Seated now, Entries so far, Tables taken) that follow the video clock |
| 2 | KPI cards | 5 | 2×3 cards: Entries, Unique customers (≈), Median visit, Avg time seated, Busiest hour, Peak in store. Each: label, big number, one-line footnote |
| 3 | Traffic by hour | 8 | Bars = entries per hour (peak bar full amber with its value, others 55% opacity); line = avg people in store (steel blue) on its own scale |
| 4 | How long visits last | 4 | Stacked histogram of visit length buckets (<5m, 5–15m, 15–30m, 30–60m, 60–90m, 90m+): amber = sat at a table, blue = didn't sit. Subtitle shows median |
| 5 | Table occupancy | 12 | Heatmap: one row per table (`T1 Window 1`), one cell per 15-min slot 08:00–20:00, cell colour = share of slot occupied, right column = whole-day utilisation %. Hour ticks every 4 cells |
| 6 | Visits | 12 | shadcn Table, 8 rows (or paginated), columns: Visit, Customer (chip), Entered, Left, Stayed, Seated, Table. Times in mono |
| 7 | Footer | full | Model stack line from `meta.pipeline` + seated threshold; "Counts are estimates from one camera. No faces are detected or stored." |

Breakpoints:
- ≤1100px: every section spans 12 (video, then KPIs, then charts stacked).
- ≤640px (phone, 390 wide): 16px gutter, card padding 16px, KPI value 24px, live counters 2×2,
  hide footage-licence badge, GitHub button, `annotated.mp4` badge, and the Visit/Left table columns.
  The occupancy heatmap scrolls sideways inside its card with the table label column sticky.
  On phone the traffic chart is 220px tall with hour ticks every 2 hours (the mock just scales the
  desktop SVG down, which is too small). No page-level horizontal scroll.

Recording choreography (for the 10–20 s glimpse): page loads dark, video plays, OSD clock and the
four live counters tick with it, then a slow scroll to the heatmap. The mock already animates the
counters; the real build drives them from `video.currentTime` (timeupdate, ~4×/s).

## 3. Theme tokens (shadcn, Tailwind v4, `src/index.css`)

Start from `npx shadcn@latest init` with base colour **neutral**, then replace/add only these.
Dark is the default (`<html class="dark">`), light via toggle (store choice in localStorage, guard with try/catch).

```css
:root {
  --radius: 0.5rem;
  --background: oklch(0.985 0 0);
  --muted-foreground: oklch(0.50 0 0);
  --chart-1: oklch(0.70 0.15 62);   /* amber: primary series, "seated", heat ramp */
  --chart-2: oklch(0.55 0.10 245);  /* steel blue: secondary series, "didn't sit" */
  --chart-3: oklch(0.70 0 0);       /* neutral: reference lines */
  --heat-0: oklch(0.955 0 0);       /* empty heat cell */
  --rec: oklch(0.63 0.22 27);       /* REC dot only */
}
.dark {
  --background: oklch(0.145 0 0);
  --card: oklch(0.185 0 0);
  --muted: oklch(0.235 0 0);
  --border: oklch(1 0 0 / 9%);
  --chart-1: oklch(0.80 0.15 72);
  --chart-2: oklch(0.70 0.09 240);
  --chart-3: oklch(0.50 0 0);
  --heat-0: oklch(0.235 0 0);
}
@theme inline {
  --color-heat-0: var(--heat-0);
  --color-rec: var(--rec);
}
```
All other shadcn neutral tokens stay default. Primary stays monochrome (no amber buttons):
amber is for data only.

Heat ramp (used by the heatmap and its legend), f = 0..1:
`f == 0 ? var(--heat-0) : color-mix(in oklab, var(--chart-1) calc(20% + f*80%), var(--heat-0))` (oklab, not oklch: oklch swings the hue toward pink when mixing with a grey).`.
Legend: "Empty" + 5 swatches (0, .25, .5, .75, 1) + "Full".

Type: **Geist** (UI) and **Geist Mono** (track IDs, timestamps, camera badge, OSD), via
`@fontsource-variable/geist` and `@fontsource-variable/geist-mono` (no Google request in the build).
Sizes: body 14px; card title 14px/500; card subtitle 13px muted; KPI value 30px/600, letter-spacing
-0.025em, `tabular-nums`, unit as 15px muted suffix; chart ticks 11px muted. All numbers `tabular-nums`.

Radius: `--radius: .5rem`; cards use `rounded-xl` (radius + 4px), video frame and buttons `rounded-lg`.
Shadows: none. Cards = `bg-card border` only.

## 4. Charts (shadcn `ChartContainer` + Recharts)

- `ChartConfig`: `entries → var(--chart-1)`, `avg_occupancy → var(--chart-2)`, `seated → var(--chart-1)`,
  `not_seated → var(--chart-2)`.
- Grid: horizontal lines only (`CartesianGrid vertical={false}`), stroke `var(--border)`. No axis lines,
  no tick lines. Y ticks at round steps (10s/20s).
- Bars: `radius={4}` on top only for single bars; stacked bars square. Bar width ~64% of band.
- Traffic: `ComposedChart` with `Bar dataKey="entries"` (use `<Cell>` to set opacity 1 on the peak,
  .55 elsewhere, and a `LabelList` on the peak only) + `Line dataKey="avg_occupancy" yAxisId="right"
  type="monotone" dot={false} strokeWidth={2}`. Right axis hidden.
- Dwell: `BarChart` with two stacked `Bar`s (`stackId="a"`), not_seated at the bottom.
- Tooltips: shadcn `ChartTooltipContent` (indicator "dot"), values with units ("31 entries", "22 min").
- Legend: small swatch + label, top-right of card header (not Recharts' default legend).
- Occupancy heatmap is **not** Recharts: a CSS grid of divs (`grid-template-columns: 96px repeat(48, minmax(10px,1fr)) 52px`, 2px gap, cell height 22px, radius 2px), shadcn `Tooltip` per cell or `title`.
- Animation: Recharts default on first render is fine; disable with `prefers-reduced-motion`.

## 5. shadcn components to add

`card`, `badge`, `button`, `table`, `tooltip`, `chart`, `separator`, `scroll-area` (heatmap on phone).
Optional: `toggle` for the theme switch. From the `dashboard-01` block reuse only the SectionCards
pattern for KPIs; do not use its sidebar or data-table with tabs.
Icons: `lucide-react` (Moon/Sun, Github, Video).

## 6. Data the dashboard reads (`public/data/day.json`)

See `sample-data.json` for a full example. All times are local clock strings for `meta.date`.

```ts
type Day = {
  schema_version: 1;
  meta: {
    venue: string; camera: string; date: string;            // "2026-11-28"
    open: string; close: string; timezone: string;          // "08:00", "20:00", "Asia/Jakarta"
    source: { title: string; url: string; license: string }; // footage credit
    pipeline: { version: string; detector: string; tracker: string; reid: string; fps_sampled: number };
    seated_threshold_s: number;                              // seated = in table zone longer than this
    video: { src: string; poster: string; clock_start: string; speed: number }; // clock at t=0, playback speed vs real time
  };
  summary: {
    entries: number; exits: number;
    unique_customers: number;          // approximate (ReID merge)
    avg_visit_s: number; median_visit_s: number;
    avg_seated_s: number; seated_share: number;   // 0..1 of visits that sat down
    peak_hour: string;                 // "13:00" (most entries)
    peak_occupancy: number; peak_occupancy_at: string;
    table_utilization: number;         // 0..1 mean across tables
  };
  hourly: { hour: string; entries: number; exits: number; avg_occupancy: number; max_occupancy: number }[];
  occupancy: { bin_minutes: 15; series: { t: string; people: number; seated: number }[] }; // drives live counters
  tables: { id: string; label: string; seats: number; utilization: number; bins: number[] }[]; // bins: 0..1 per slot, length = (close-open)/bin_minutes
  dwell_histogram: { label: string; min_s: number; max_s: number | null; seated: number; not_seated: number }[];
  visits: { id: string; customer: string; enter: string; exit: string; duration_s: number; seated_s: number; table: string | null }[];
};
```

Live counters: at video clock `c`, In store / Seated = `occupancy.series[slot(c)]`, Entries so far =
count of `visits` with `enter <= c`, Tables taken = tables with `bins[slot(c)] > 0.5`.
If the video should match counters exactly, the pipeline may later add a per-second
`clip_counters: { t, people, seated, entries }[]` for the clip window; not needed for v1.

## 7. Copy rules

Plain words a cafe owner would use: "Entries", "Unique customers", "Median visit", "Avg time seated",
"Busiest hour", "Peak in store", "How long visits last", "Table occupancy", "Visits".
No "AI-powered", no "insights", no "real-time" (it isn't). Customer IDs are labelled as anonymous
appearance matches. Estimates are marked "≈".

## 8. Done checks for the build worker

- Matches the mock at 1440 and 390 widths, dark and light; no horizontal page scroll at 390.
- Text contrast ≥ 4.5:1 for body and tick labels in both themes; amber is never used for text on white.
- Video has `muted playsinline` so it autoplays on iPhone; poster shows before load.
- Loads `day.json` with a clear error card if missing; builds to static files (`vite build`) with no backend.
