# Seatwise Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An open-source Python tool that turns a cafe CCTV video into customer metrics (entries, approximate unique customers, visit length, time seated, table occupancy) plus an annotated video and a static shadcn dashboard.

**Architecture:** A pure-Python core (zones, events, re-identification merge, metrics, export) that is fully unit-tested on synthetic tracks, wrapped by a thin vision layer (RF-DETR person detection, ByteTrack tracking and annotation via `supervision`) and a stdlib `argparse` CLI. The CLI writes `day.json` (the dashboard's input), a SQLite file, an annotated MP4 and a GIF. The dashboard is a separate static Vite + React + shadcn app in `dashboard/` that only reads `day.json`.

**Tech Stack:** Python 3.11+, uv, `rfdetr` (Apache-2.0), `supervision` (MIT), OpenCV (`opencv-python-headless`), NumPy, PyYAML, pytest, ruff. Dashboard: Vite, React, TypeScript, Tailwind v4, shadcn/ui, Recharts, Vitest. GitHub Actions CI.

**Spec:** `C:\Users\Hoky Lagito\.orca\bots\portfolio-lead\projects\cafe-cctv\design.md` (copied into the repo as `docs/design.md` in Task 1). Dashboard spec: `C:\Users\Hoky Lagito\.orca\bots\design\projects\cafe-cctv\DESIGN.md` plus `mock.html` and `sample-data.json` (copied into `docs/dashboard/` in Task 8).

## Global Constraints

- Repo `richielagito/seatwise`, public, MIT license. Local path `C:\Users\Hoky Lagito\vscode\seatwise`.
- Every commit message ends with `Co-Authored-By: Richie Lagito <richielagito1@gmail.com>` (keep any AI co-author line too).
- No AGPL dependencies (no `ultralytics`). Check the license of every new dependency before adding it.
- No facial recognition, no face crops stored. Re-identification uses body appearance only.
- No model weights, videos or generated outputs in git. `.gitignore` covers `weights/`, `data/`, `runs/`, `*.mp4` (except a small README GIF under `docs/media/`).
- Footage: stock or public footage only, with source title, URL and license recorded in `demo/SOURCES.md` and in `day.json` `meta.source`.
- The `day.json` shape is exactly the `Day` type in the dashboard spec, section 6, with one change: `occupancy.bin_minutes` is a `number` (default 15), not the literal `15`.
- Copy rules from the dashboard spec, section 7: no "AI-powered", "insights" or "real-time". Mark estimates with "≈".
- Merges follow the owner's rule: worker branch `feat/<task>`; review passes; CI is green; then merge to main and delete the branch. This repo has no production deploy.

## Review Focus

1. **ID switches and flicker:** one person's track breaks into several short tracks. Expected: visits shorter than `min_visit_s` (default 5) are dropped, and the re-identification merge rejoins the fragments. (Tests in Tasks 2 and 4.)
2. **Jitter on the entrance line:** someone standing on the door line produces many crossings. Expected: a crossing only counts after the anchor has stayed on the new side for `hysteresis_frames` (default 3). (Test in Task 2.)
3. **People already inside when the video starts, or still inside when it ends:** expected, they count as visits with `entered_via_door=False`. Their enter/exit time is the first or last time they're seen, and they don't count toward `summary.entries`. (Test in Task 2.)
4. **Empty or quiet footage:** no people detected. Expected: valid `day.json` with zero counts, `median_visit_s` set to 0, and no crash. (Test in Task 3.)
5. **Zones that don't fit the video:** zones authored for a different resolution, or polygons outside the frame. Expected: a clear error naming the zone and the frame size, raised before any processing. (Test in Task 1.)

---

## File Structure

```
seatwise/
  pyproject.toml            # uv project, ruff + pytest config, console script `seatwise`
  LICENSE  README.md  .gitignore
  .github/workflows/ci.yml  # python lint+tests; dashboard build+tests
  src/seatwise/
    config.py      # CameraConfig, Line, Table; load_config(path, frame_size)
    geometry.py    # anchor(), point_in_polygon(), side_of_line()
    events.py      # Observation, Visit, build_visits()
    reid.py        # appearance_embedding(), merge_customers()
    metrics.py     # DayMeta, build_day()
    export.py      # write_outputs()
    vision.py      # Detector protocol, RfDetrDetector, run_video() -> observations + embeddings
    annotate.py    # Annotator: boxes, IDs, zones, counters onto frames; write mp4/gif
    draw_zones.py  # interactive zone authoring on the first frame
    cli.py         # `seatwise run`, `seatwise draw-zones`
  tests/           # one test file per core module + test_cli_smoke.py
  demo/zones.yaml  demo/SOURCES.md
  scripts/download_demo.py  # fetches demo footage + weights into data/ and weights/
  docs/design.md  docs/dashboard/  docs/media/
  dashboard/       # Vite + React + shadcn app, reads public/data/day.json
```

---

### Task 1: Repo scaffold, config and geometry

**Model:** gemini-4-neon-medium

**Files:**
- Create: `pyproject.toml`, `LICENSE` (MIT, "Richie Lagito"), `.gitignore`, `README.md` (one-line placeholder), `docs/design.md` (copy of the spec), `.github/workflows/ci.yml` (python job only: `uv sync`, `ruff check`, `pytest`), `src/seatwise/__init__.py`, `src/seatwise/geometry.py`, `src/seatwise/config.py`
- Test: `tests/test_geometry.py`, `tests/test_config.py`

**Interfaces:**
- Produces:
  - `Point = tuple[float, float]`; `BBox = tuple[float, float, float, float]` (x1, y1, x2, y2, pixels)
  - `anchor(bbox: BBox) -> Point` returns the bottom-centre point (feet).
  - `point_in_polygon(p: Point, polygon: list[Point]) -> bool`
  - `side_of_line(p: Point, a: Point, b: Point) -> int` returns +1, -1 or 0 (the sign of the cross product).
  - `@dataclass(frozen=True) Line(a: Point, b: Point, inside: int)`: `inside` is the side (+1 or -1) that counts as inside the cafe.
  - `@dataclass(frozen=True) Table(id: str, label: str, seats: int, polygon: list[Point])`
  - `@dataclass(frozen=True) CameraConfig(name: str, frame_size: tuple[int, int], entrance: Line | None, tables: list[Table])`
  - `load_config(path: Path, frame_size: tuple[int, int] | None = None) -> CameraConfig`: reads YAML with keys `name`, `frame_size: [w, h]`, `entrance: {a, b, inside}`, `tables: [{id, label, seats, polygon}]`. When `frame_size` is given and differs from the file's, it raises `ConfigError` with a message containing both sizes. Any polygon or line point outside `[0,w]x[0,h]` raises `ConfigError` naming the zone id.

- [ ] **Step 1:** The repo already exists (public, MIT LICENSE committed on main, Orca project "seatwise"). Add `pyproject.toml` (uv, python ≥3.11, deps `numpy`, `pyyaml`, `opencv-python-headless`, `supervision`, `rfdetr`; dev deps `pytest`, `ruff`; console script `seatwise = "seatwise.cli:main"`).
- [ ] **Step 2: Write failing tests**
  - `test_anchor_is_bottom_centre`: `anchor((10,20,30,60)) == (20,60)`
  - `test_point_in_polygon_square`: inside `(5,5)` is True; outside `(15,5)` is False, for the square `[(0,0),(10,0),(10,10),(0,10)]`
  - `test_side_of_line_signs`: for the line `(0,0)->(10,0)`, `(5,5)` and `(5,-5)` give opposite non-zero signs, and `(5,0)` gives 0
  - `test_load_config_roundtrip`: a tmp YAML with 2 tables loads, giving `len(cfg.tables)==2` and `cfg.entrance.inside in (1,-1)`
  - `test_load_config_frame_size_mismatch`: file `[1280,720]` loaded with `(1920,1080)` raises `ConfigError` whose message contains `"1280x720"` and `"1920x1080"`
  - `test_load_config_zone_out_of_frame`: table `t3` with a point at `(2000,10)` in a 1280x720 frame raises `ConfigError` whose message contains `"t3"`
- [ ] **Step 3:** Run `uv run pytest -q`. Expected: the tests fail with import errors.
- [ ] **Step 4:** Implement `geometry.py` and `config.py`, with `ConfigError(ValueError)` in `config.py`.
- [ ] **Step 5:** Run `uv run pytest -q` and `uv run ruff check`. Expected: all pass.
- [ ] **Step 6:** Commit with the owner trailer and push branch `feat/scaffold`. CI is green.

### Task 2: Events engine (visits, entries, seated time)

**Model:** gemini-4-neon-medium

**Files:**
- Create: `src/seatwise/events.py`
- Test: `tests/test_events.py`

**Interfaces:**
- Consumes: `anchor`, `point_in_polygon`, `side_of_line`, `CameraConfig` (Task 1).
- Produces:
  - `@dataclass(frozen=True) Observation(t: float, track_id: int, bbox: BBox)`: `t` is seconds from the video start.
  - `@dataclass Visit(track_id: int, enter_t: float, exit_t: float, entered_via_door: bool, exited_via_door: bool, seated_s: float, table_id: str | None, table_s: dict[str, float])`: `table_id` is the table with the most seated time, or None; `duration_s` is a property.
  - `build_visits(observations: Iterable[Observation], cfg: CameraConfig, *, seated_threshold_s: float = 60, min_visit_s: float = 5, hysteresis_frames: int = 3) -> list[Visit]`

Rules: group observations by track and sort by `t`. Visit span = first to last observation. `entered_via_door` is True when the track's anchor crosses `cfg.entrance` from outside to inside and stays there for `hysteresis_frames` consecutive observations, near its start. Time in a table polygon accumulates per table; a stretch counts toward `seated_s` only when one continuous stay is at least `seated_threshold_s`. Drop visits shorter than `min_visit_s`. With `cfg.entrance is None`, every visit has `entered_via_door=False`.

- [ ] **Step 1: Write failing tests**, using a helper `walk(track_id, points, t0, dt)` that builds observations from anchor points:
  - `test_enter_through_door_counts_entry`: a track crossing outside→inside gives `entered_via_door is True`.
  - `test_jitter_on_line_is_one_entry`: a track oscillating across the line every frame for 2 s, then settling inside, gives exactly one visit with `entered_via_door is True`.
  - `test_present_at_start_not_an_entry`: a track first seen inside gives `entered_via_door is False` and `enter_t == first t`.
  - `test_seated_requires_threshold`: 70 s inside table `t1` gives `seated_s == pytest.approx(70, abs=dt)` and `table_id == "t1"`; 30 s gives `seated_s == 0` and `table_id is None`.
  - `test_short_flicker_dropped`: a 2 s track is not returned.
  - `test_two_tables_picks_longest`: 80 s at `t1` then 120 s at `t2` gives `table_id == "t2"` and `table_s` with both keys.
- [ ] **Step 2:** Run `uv run pytest tests/test_events.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `events.py`.
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5:** Commit and push `feat/events`.

### Task 3: Metrics and export (`day.json` + SQLite)

**Model:** gemini-4-neon-medium

**Files:**
- Create: `src/seatwise/metrics.py`, `src/seatwise/export.py`, `tests/fixtures/day.schema.json` (a JSON Schema hand-written from the `Day` type, including the `bin_minutes: number` change)
- Test: `tests/test_metrics.py`, `tests/test_export.py`

**Interfaces:**
- Consumes: `Visit`, `CameraConfig` (Tasks 1 and 2); `customers: dict[int, str]` from Task 4. Until Task 4 merges, tests pass `{v.track_id: f"C-{i:03d}"}`.
- Produces:
  - `@dataclass DayMeta(venue: str, camera: str, date: str, timezone: str, clock_start: str, source: dict, pipeline: dict, video: dict)`: `clock_start` is "HH:MM:SS", the wall-clock time at video t=0.
  - `build_day(visits: list[Visit], customers: dict[int, str], cfg: CameraConfig, meta: DayMeta, *, seated_threshold_s: float, bin_minutes: int = 15, open_close: tuple[str, str] | None = None) -> dict`: returns a dict matching `Day`. When `open_close` is None, open is the clock at the first observation and close is the clock at the last, rounded outward to `bin_minutes`. `tables[].bins` has length `(close-open)/bin_minutes`, and each value is the 0..1 fraction of that slot the table was occupied. `summary.entries` counts only `entered_via_door` visits. `unique_customers = len(set(customers.values()))`. With no visits, all numbers are 0, lists are empty except `tables` (bins all 0), and `peak_hour` and `peak_occupancy_at` equal `open`.
  - `write_outputs(day: dict, out_dir: Path) -> None`: writes `out_dir/day.json` (UTF-8, indent 2) and `out_dir/seatwise.sqlite` with tables `visits` and `hourly`, mirroring the JSON lists.

- [ ] **Step 1: Write failing tests**
  - `test_build_day_matches_schema`: 3 synthetic visits; the result validates against `tests/fixtures/day.schema.json` using `jsonschema` (dev dependency, MIT).
  - `test_entries_exclude_present_at_start`: 2 door visits plus 1 present-at-start visit gives `summary.entries == 2` and `len(visits) == 3`.
  - `test_unique_customers_from_mapping`: 4 visits mapped to 3 customer ids gives `summary.unique_customers == 3`.
  - `test_table_bins_fraction`: table `t1` occupied 07:00–07:07:30 with `bin_minutes=15` and open "07:00" gives `bins[0] == pytest.approx(0.5)`.
  - `test_empty_day_valid`: no visits gives a schema-valid result with `summary.entries == 0` and `summary.median_visit_s == 0`.
  - `test_write_outputs_files`: writes into `tmp_path`, both files exist, and `sqlite3` shows `visits` with 3 rows.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement `metrics.py` and `export.py`. Clock arithmetic uses `datetime` on `meta.date` plus `clock_start` plus `t`.
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5:** Commit and push `feat/metrics`.

### Task 4: Re-identification merge (approximate unique customers)

**Model:** gemini-4-neon-medium

**Files:**
- Create: `src/seatwise/reid.py`
- Test: `tests/test_reid.py`

**Interfaces:**
- Consumes: `Visit` (Task 2).
- Produces:
  - `appearance_embedding(crops: list[np.ndarray]) -> np.ndarray`: an L2-normalised HSV histogram (H 16 × S 8 bins) of the torso region (the middle 20–60% of each crop's height), averaged over up to 10 crops. `# ponytail: colour histogram ReID; swap in OSNet embeddings if merges are poor.`
  - `merge_customers(visits: list[Visit], embeddings: dict[int, np.ndarray], *, threshold: float = 0.85) -> dict[int, str]`: maps every `track_id` to `"C-001"`-style ids. Two tracks may merge only when their time spans don't overlap and their cosine similarity is ≥ `threshold`. Use greedy union-find in order of similarity. A track with no embedding gets its own id. Ids are numbered in order of first `enter_t`.

- [ ] **Step 1: Write failing tests**
  - `test_identical_nonoverlapping_merge`: tracks 1 (0–100 s) and 2 (200–300 s) with the same embedding share an id.
  - `test_overlapping_never_merge`: identical embeddings with overlapping spans give different ids.
  - `test_dissimilar_stay_apart`: orthogonal embeddings give different ids.
  - `test_ids_ordered_by_first_entry`: the earliest visit gets `"C-001"`.
  - `test_embedding_normalised`: two random crops give an embedding with `np.linalg.norm(e) == pytest.approx(1)`.
  - `test_fragmented_track_rejoined`: Review Focus 1. Three non-overlapping fragments with near-identical embeddings (cosine 0.95) get one id.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement `reid.py`.
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5:** Commit and push `feat/reid`.

### Task 5: Vision layer, annotation and `seatwise run`

**Model:** gemini-4-neon-high (heavier dependencies, model integration)

**Files:**
- Create: `src/seatwise/vision.py`, `src/seatwise/annotate.py`, `src/seatwise/cli.py`
- Test: `tests/test_cli_smoke.py`

**Interfaces:**
- Consumes: everything from Tasks 1–4.
- Produces:
  - `class Detector(Protocol): def __call__(self, frame: np.ndarray) -> sv.Detections` (person class only, confidence ≥ `conf`).
  - `RfDetrDetector(model: str = "base", conf: float = 0.4, weights_dir: Path = Path("weights"))`
  - `run_video(path: Path, detector: Detector, *, fps_sampled: float = 5, on_frame: Callable[[float, np.ndarray, sv.Detections], None] | None = None) -> tuple[list[Observation], dict[int, list[np.ndarray]]]`: samples frames at `fps_sampled`, tracks them with `sv.ByteTrack`, and collects up to 10 evenly spaced crops per track.
  - `Annotator(cfg: CameraConfig, out_mp4: Path, fps: float)`: draws boxes with track ids, the entrance line, table polygons (filled when occupied) and a counter box (in store, seated, entries) onto each frame. `close()` finishes the MP4, then writes `out_mp4.with_suffix(".gif")` for the first 15 s at 640 px wide.
  - CLI: `seatwise run VIDEO --zones ZONES.yaml --out DIR --date YYYY-MM-DD --clock-start HH:MM:SS [--fps 5] [--seated-threshold 60] [--bin-minutes 15] [--source-title T --source-url U --source-license L] [--no-video]`. It runs the pipeline end to end and calls `write_outputs`, with `meta.video.src = "video/annotated.mp4"`.

- [ ] **Step 1: Write a failing smoke test** with a fake detector. Use `cv2.VideoWriter` to generate a 6 s, 320×240 synthetic video of a white rectangle moving from outside the entrance across it into a table zone. Monkeypatch the detector to return the rectangle's bbox. Assert that `seatwise run` (via `cli.main([...])`) exits 0, that `DIR/day.json` validates against the schema with `summary.entries == 1`, and that `DIR/annotated.mp4` exists.
- [ ] **Step 2:** Run the test. Expected: FAIL.
- [ ] **Step 3:** Implement `vision.py`, `annotate.py` and `cli.py`. The weights download into `weights/` on first use (rfdetr's own download, with its cache dir pointed there).
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS. Then run a manual check on any short public pedestrian clip: `uv run seatwise run sample.mp4 --zones demo/zones.yaml --out runs/try --date 2026-11-28 --clock-start 08:00:00`. It completes, and the annotated MP4 shows boxes and ids.
- [ ] **Step 5:** Commit and push `feat/vision`. Then run the Neon Medium review, and ask whether CI needs `rfdetr` installed. Keep CI on the fake detector: do not download weights in CI.

### Task 6: Zone drawing helper

**Model:** gemini-4-neon-medium

**Files:**
- Create: `src/seatwise/draw_zones.py`; add the `draw-zones` subcommand to `cli.py`
- Test: `tests/test_draw_zones.py`

**Interfaces:**
- Produces: `zones_to_yaml(name: str, frame_size: tuple[int,int], entrance: Line | None, tables: list[Table]) -> str`, the inverse of `load_config`. CLI: `seatwise draw-zones VIDEO --out zones.yaml` opens the first frame in an OpenCV window. Keys: `e` sets the entrance (2 clicks, then a click on the inside side); `t` adds a table (clicks, Enter to close, then prompts for label and seats in the terminal); `s` saves; `q` quits.

- [ ] **Step 1:** Write the failing test `test_zones_yaml_roundtrip`: `load_config` applied to the output of `zones_to_yaml(...)` returns an equal `CameraConfig`.
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Implement. The interactive window isn't unit-tested; check it manually once on the demo video.
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5:** Commit and push `feat/draw-zones`.

### Task 7: Demo footage and demo outputs

**Model:** gemini-4-neon-medium

**Files:**
- Create: `scripts/download_demo.py`, `demo/zones.yaml`, `demo/SOURCES.md`, `docs/media/demo.gif` (≤ 8 MB), `dashboard/public/data/day.json`, `dashboard/public/video/annotated.mp4` (≤ 25 MB, H.264, or downloaded by the script if larger), `dashboard/public/video/poster.jpg`

**Owner decision (2026-12-03):** the annotated video and its live counters come from a real stock/public clip run through the pipeline. The charts (hourly traffic, dwell histogram, table heatmap, visits table) come from a clearly labelled **sample day**, generated by `scripts/make_sample_day.py --from runs/demo/day.json --out dashboard/public/data/day.json --seed 7`. The script keeps the real clip's `meta` (source, pipeline, video, tables) and, for the clip window, its real visits; it fills the rest of the open hours (08:00–20:00) with simulated visits whose duration and seated-share distributions are drawn from the real run (fallback defaults if the clip has fewer than 5 visits). It sets `meta.sample_day: true` (an added boolean; add it to the schema in `tests/fixtures/day.schema.json` and to the dashboard's `Day` type). The dashboard shows a visible "Sample day — charts simulated from the demo clip" badge whenever `meta.sample_day` is true, and the README states this plainly. Test: `tests/test_sample_day.py::test_sample_day_marked_and_keeps_clip_visits`: the output has `meta.sample_day is True`, contains every real visit id, and validates against the schema.

- [ ] **Step 1:** Pick footage that meets the Global Constraints license rule. Write its title, URL and license to `demo/SOURCES.md`.
- [ ] **Step 2:** `scripts/download_demo.py` downloads it to `data/` and verifies a SHA-256.
- [ ] **Step 3:** Author `demo/zones.yaml` with `seatwise draw-zones`.
- [ ] **Step 4:** Run `seatwise run` with the source flags, writing to `runs/demo`. Check by eye that boxes, ids, zones and counters look right. Tune `--seated-threshold` and `conf` if needed, and record the final command in `demo/SOURCES.md`.
- [ ] **Step 5:** Copy the outputs into `dashboard/public/` and `docs/media/` as listed above.
- [ ] **Step 6:** Commit and push `feat/demo`.

### Task 8: Dashboard

**Model:** gemini-4-neon-high (UI feature work). Load the `gemini-frontend-design` and `impeccable` skills.

**Files:**
- Create: the `dashboard/` Vite + React + TS app; `docs/dashboard/` (copies of DESIGN.md, mock.html and the screenshots); `dashboard/src/lib/clock.ts`; `dashboard/src/lib/clock.test.ts`
- Modify: `.github/workflows/ci.yml` to add a dashboard job (`npm ci`, `npm test`, `npm run build`)

**Interfaces:**
- Consumes: `dashboard/public/data/day.json` (Task 7), or Pinch's `sample-data.json` (with `bin_minutes` kept numeric) until Task 7 merges.
- Produces: `slotIndex(clock: string, open: string, binMinutes: number): number`, `liveCounters(day: Day, clock: string): { inStore: number; seated: number; entriesSoFar: number; tablesTaken: number }`, following the dashboard spec's "Live counters" rule. `videoClock(day: Day, currentTimeS: number): string` = `meta.video.clock_start` + `currentTimeS × meta.video.speed`.

- [ ] **Step 1:** Scaffold with Vite (react-ts), Tailwind v4 and shadcn. Add the components from the dashboard spec, section 5. Apply the tokens from section 3 exactly.
- [ ] **Step 2: Write failing Vitest tests**: `slotIndex("08:16","08:00",15) === 1`; `liveCounters` on sample data at `meta.open` gives `entriesSoFar === 0`; `videoClock` with speed 4 at 30 s gives clock_start + 2 min; a clock before open clamps to slot 0; a clock after close clamps to the last slot.
- [ ] **Step 3:** Run `npm test`. Expected: FAIL.
- [ ] **Step 4:** Implement `clock.ts`. Build the page to match `mock.html`, section by section (spec, section 2), with charts per section 4 and copy per section 7. Show an error card when `day.json` is missing.
- [ ] **Step 5:** Run `npm test` and `npm run build`. Expected: PASS. Then run the spec's section 8 done checks in a browser at 1440 and 390, dark and light, and save screenshots to `docs/media/`.
- [ ] **Step 6:** Commit and push `feat/dashboard`. Ask Pinch (Design) to check the screenshots against the mock before merging.

### Task 9: README and release polish

**Model:** gemini-4-neon-medium

**Files:**
- Modify: `README.md`; `pyproject.toml` (version `0.1.0`)
- Create: `CONTRIBUTING.md` (short), `docs/how-it-works.md`

- [ ] **Step 1:** Study the READMEs of 3 well-known open-source repos (for example `roboflow/supervision`, `ultralytics/ultralytics` for structure only, and `shadcn-ui/ui`) and note the structure.
- [ ] **Step 2:** Write the README in this order:
  1. Centred name, one-line tagline and badges (CI, license, Python)
  2. Hero GIF (`docs/media/demo.gif`)
  3. What it measures, in plain words
  4. Dashboard screenshot
  5. Quickstart (`uv sync`, download the demo, `seatwise run`, open the dashboard with `npm run dev`)
  6. Use it on your own camera (`draw-zones`)
  7. How it works: a pipeline diagram in Mermaid, plus a link to `docs/how-it-works.md`
  8. Output format (`day.json` fields)
  9. Accuracy and limitations, stated honestly (approximate ReID, single camera, lighting and occlusion)
  10. Privacy (no faces, no identities)
  11. Roadmap
  12. Credits (RF-DETR, supervision, footage source)
  13. License
- [ ] **Step 3:** Run a link check: every relative link and image path in the README exists (`python -c` script or `lychee` if available).
- [ ] **Step 4:** Commit and push `feat/readme`. Then run the final whole-repo review with gemini-4-carbon-high: from a fresh clone, the README quickstart works and CI is green.

---

**After the plan:** add the portfolio entry (`slug: seatwise`, githubUrl only, no demoUrl, screenshot `public/projects/seatwise.webp`, case-study fields filled) as a separate task on the portfolio repo. Pushing portfolio main needs the owner's yes.
