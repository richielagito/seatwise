# Demo Footage Sources

## Primary Demo Clip

- **Title:** Customers in a minimalist style restaurant
- **Source Page:** https://mixkit.co/free-stock-video/customers-in-a-minimalist-style-restaurant-4385/
- **Direct Media URL (720p):** https://assets.mixkit.co/videos/4385/4385-720.mp4
- **SHA-256:** `0949077e575842910401fda801dea0aaa47f259064ccd0d32d89f53652a45af3`
- **Resolution / Length:** 1280x720, 24 fps, 15.0 s time-lapse (359 frames)
- **License:** Mixkit Stock Video Free License (https://mixkit.co/license/#videoFree) — permits free commercial and non-commercial use, modification, and redistribution of derived works; raw source clip is not committed to git and is fetched on demand via `scripts/download_demo.py`. Per Mixkit User Terms §10, the MIT license in `LICENSE` applies to the Seatwise codebase, while the committed annotated derivative media (`dashboard/public/video/annotated.mp4`, `dashboard/public/video/poster.jpg`, and `docs/media/demo.gif`) remain subject to the Mixkit Stock Video Free License.
- **Attribution:** Stock footage via Mixkit (Envato). No identifiable private-camera customers; stock time-lapse clip chosen for its fixed, elevated CCTV-like interior angle showing an entrance door, bar counter, and four banquette tables.

## Time-Lapse Parameter Notes

Because the source clip is a 15.0 s time-lapse compressing roughly 30 minutes of lunch service (~120x normal speed):

- `--seated-threshold 2`: 2 seconds of video corresponds to ~4 minutes of real-world dining time, whereas the default 60 s normal-speed threshold would exceed the entire 15 s clip.
- `--video-speed 120`: records the time-lapse speed multiplier in `day.json` (`meta.video.speed`), so playing the 15 s clip advances the dashboard wall clock from `12:00:00` to `12:30:00` across two 15-minute occupancy bins.
- `--nms-iou 0.5`: suppresses duplicate overlapping RF-DETR person detections at `--conf 0.35` while retaining backlit doorway detections.

## Reproduction Commands

Download the demo clip and verify its checksum:

```bash
uv run python scripts/download_demo.py
```

Run the pipeline on the demo clip:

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
  --nms-iou 0.5 \
  --video-speed 120 \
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
