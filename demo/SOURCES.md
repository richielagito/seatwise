# Demo Footage Sources

## Primary Demo Clip

- **Title:** Customers in a minimalist style restaurant
- **Source Page:** https://mixkit.co/free-stock-video/customers-in-a-minimalist-style-restaurant-4385/
- **Direct Media URL (720p):** https://assets.mixkit.co/videos/4385/4385-720.mp4
- **SHA-256:** `0949077e575842910401fda801dea0aaa47f259064ccd0d32d89f53652a45af3`
- **Resolution / Length:** 1280x720, 24 fps, 15.0 s time-lapse (359 frames)
- **License:** Mixkit Stock Video Free License (https://mixkit.co/license/#videoFree) — permits free commercial and non-commercial use and derived works; raw source clip is not committed to git and is fetched on demand via `scripts/download_demo.py`.
- **Attribution:** Stock footage via Mixkit (Envato). No identifiable private-camera customers; stock time-lapse clip chosen for its fixed, elevated CCTV-like interior angle showing an entrance door, bar counter, and four banquette tables.

## Reproduction Commands

Download the demo clip and verify its checksum:

```bash
uv run python scripts/download_demo.py
```

Run the pipeline on the demo clip (updated after final tuning):

```bash
uv run seatwise run data/demo.mp4 \
  --zones demo/zones.yaml \
  --out runs/demo \
  --date 2026-11-28 \
  --clock-start 12:00:00 \
  --fps 10 \
  --seated-threshold 2 \
  --min-visit 1 \
  --conf 0.35 \
  --venue "Minimalist Bistro (Demo)" \
  --timezone "Europe/Paris" \
  --source-title "Customers in a minimalist style restaurant" \
  --source-url "https://mixkit.co/free-stock-video/customers-in-a-minimalist-style-restaurant-4385/" \
  --source-license "Mixkit Stock Video Free License"
```

Generate the labelled sample-day dashboard dataset from the real clip run:

```bash
uv run python scripts/make_sample_day.py \
  --from runs/demo/day.json \
  --out dashboard/public/data/day.json \
  --seed 7
```
