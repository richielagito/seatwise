# Cafe CCTV Analytics â€” Design (draft, 2026-12-03)

Repo: richielagito/seatwise (public, MIT). Dashboard: shadcn (owner confirmed over Streamlit).

## Intent
Open-source portfolio project showing the owner can do computer vision. Turns ordinary cafe/restaurant CCTV footage into customer data an owner can use. Not research-grade; "just enough to show capability". Adds a new technical area to a portfolio that is mostly web apps.

## Goals
- From a recorded video: count entries, estimate unique customers that day, time each person stays, time seated at tables, table occupancy over time, busy hours.
- Annotated output video (boxes, track IDs, zones, live counters) for the portfolio glimpse.
- Dashboard that presents one "day at a cafe" from the pipeline output.
- Top-quality README modeled on big open-source repos (hero GIF, badges, features, quickstart, architecture diagram, how it works, limitations, roadmap, license, credits).
- Runs locally on a normal laptop (CPU OK, GPU optional).

## Non-goals
- No live demo, no hosted demo link, no paid server.
- No real-time multi-camera production system.
- No facial recognition, no storing identities.

## Anti-goals
- Using real customers' footage without consent.
- An AGPL dependency that forces the whole repo's license.
- Claiming accuracy it doesn't have: README states limitations honestly.

## Constraints
- Footage: free stock cafe video or public datasets with licenses allowing redistribution of derived clips; record source + license in README.
- License: permissive (MIT or Apache-2.0). Detector RF-DETR (Apache-2.0) via Roboflow `supervision` (MIT) for tracking (ByteTrack), zones and annotation.
- Every commit ends with `Co-Authored-By: Richie Lagito <richielagito1@gmail.com>` (plus any AI line).
- Owner's C: drive is nearly full: keep model weights / sample videos out of git (download script), watch disk use.

## Approaches
1. Python pipeline + simple dashboard (chosen by owner). Focus stays on the CV; recruiters read the pipeline code.
2. Pipeline + separate web backend + Next.js dashboard. Rejected: effort goes to web work the portfolio already shows.
3. All in-browser (ONNX/TF.js). Rejected: weaker models, fiddly.

Dashboard tech (my call, from owner's "use shadcn as the design foundation"): shadcn is React, so the dashboard is a static Vite + React + TypeScript + Tailwind + shadcn/ui app (shadcn charts = Recharts) that reads the pipeline's JSON export. No backend. This replaces Streamlit from option 1; the pipeline itself is unchanged. Visual design by Pinch (Design bot) on top of shadcn.

## How it works (pipeline)
1. Ingest video (OpenCV), sample frames at a configurable rate.
2. Detect people (RF-DETR, person class only).
3. Track across frames (ByteTrack via supervision) giving track IDs.
4. Zones from a per-camera config file (YAML/JSON polygons + lines drawn once): entrance line, table polygons, counter/queue area.
5. Events: line crossings (enter/exit), zone enter/leave per track; seated = in a table zone for > N seconds.
6. Re-identification (approximate unique customers): appearance embedding per track (lightweight ReID model, e.g. OSNet via a permissive package, or color-histogram fallback), merge tracks within a day whose embeddings match. Body appearance only, no faces.
7. Metrics: visits, unique customers, dwell time per visit, seated time, table occupancy timeline, hourly traffic.
8. Outputs: SQLite + JSON export for the dashboard, annotated MP4, short GIF for README/portfolio.
CLI: e.g. `cctv-analytics run video.mp4 --zones zones.yaml --out runs/demo`.
Also a tiny zone-drawing helper (click points on first frame) so others can configure their own camera.

## Quality
- Tests for the pure logic (events, dwell, occupancy, merging) with synthetic tracks; no model needed in tests.
- CI on GitHub Actions: lint (ruff), tests, dashboard build.

## Dashboard design (Pinch, 2026-12-03)
Folder: C:\Users\Hoky Lagito\.orca\bots\design\projects\cafe-cctv (DESIGN.md spec, mock.html, sample-data.json + gen-sample.mjs, screenshots). "Control-room calm": shadcn neutral, monochrome UI, amber for data only, dark default, single page. Dashboard reads public/data/day.json; the pipeline's JSON export must match the TS type in DESIGN.md section 6 (video.clock_start required). Show the owner DESIGN.md before it goes into the repo.

## Left to the builder
Exact ReID model choice, frame rate defaults, package layout (uv/pyproject), dashboard page structure (Pinch's design), demo footage selection.

## Portfolio
Once done: project entry in portfolio `lib/data/projectData.json` with githubUrl, no demoUrl, screenshot at `public/projects/<slug>.webp`, case-study fields filled.
