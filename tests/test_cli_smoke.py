"""Smoke and unit tests for the vision layer, annotator, and ``seatwise run`` CLI."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import av
import cv2
import jsonschema
import numpy as np
import pytest
import supervision as sv
from PIL import Image

from seatwise import cli
from seatwise.annotate import Annotator
from seatwise.config import CameraConfig, Line, Table
from seatwise.vision import ByteTrack, RfDetrDetector, run_video

SCHEMA_PATH = Path(__file__).parent / "fixtures" / "day.schema.json"


def _load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _write_synthetic_video(
    path: Path,
    *,
    width: int = 320,
    height: int = 240,
    fps: float = 10.0,
    duration_s: float = 6.2,
    include_person: bool = True,
) -> Path:
    """Create a synthetic MP4 with a white rectangle walking across y=80 into a table zone."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (width, height))
    assert writer.isOpened(), f"Failed to open VideoWriter for {path}"

    total_frames = int(round(duration_s * fps))
    box_w, box_h = 28, 48
    cx = 160

    try:
        for i in range(total_frames):
            frame = np.full((height, width, 3), 20, dtype=np.uint8)
            if include_person:
                t = i / fps
                if t < 1.0:
                    y2 = 55
                elif t < 2.5:
                    frac = (t - 1.0) / 1.5
                    y2 = int(round(55 + frac * (190 - 55)))
                else:
                    y2 = 190
                x1 = cx - box_w // 2
                x2 = cx + box_w // 2
                y1 = max(0, y2 - box_h)
                cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 255, 255), thickness=-1)
            writer.write(frame)
    finally:
        writer.release()

    return path


def _write_zones_yaml(path: Path, *, frame_size: tuple[int, int] = (320, 240)) -> Path:
    w, h = frame_size
    content = (
        f"name: cam-test\n"
        f"frame_size: [{w}, {h}]\n"
        f"entrance:\n"
        f"  a: [0, 80]\n"
        f"  b: [{w}, 80]\n"
        f"  inside: 1\n"
        f"tables:\n"
        f"  - id: t1\n"
        f"    label: Table 1\n"
        f"    seats: 2\n"
        f"    polygon: [[100, 140], [220, 140], [220, 220], [100, 220]]\n"
    )
    path.write_text(content, encoding="utf-8")
    return path


class _WhiteBoxDetector:
    """Fake detector that locates the bright white rectangle in synthetic frames."""

    name = "FakeWhiteBox"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.calls = 0

    def __call__(self, frame: np.ndarray) -> sv.Detections:
        self.calls += 1
        mask = frame[:, :, 0] > 200
        ys, xs = np.where(mask)
        if ys.size == 0:
            return sv.Detections.empty()
        xyxy = np.array(
            [[float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())]],
            dtype=np.float32,
        )
        return sv.Detections(
            xyxy=xyxy,
            confidence=np.array([0.95], dtype=np.float32),
            class_id=np.array([1], dtype=int),
        )


def test_cli_run_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video_path = _write_synthetic_video(tmp_path / "synthetic.mp4")
    zones_path = _write_zones_yaml(tmp_path / "zones.yaml")
    out_dir = tmp_path / "out"

    monkeypatch.setattr(cli, "RfDetrDetector", _WhiteBoxDetector)

    exit_code = cli.main(
        [
            "run",
            str(video_path),
            "--zones",
            str(zones_path),
            "--out",
            str(out_dir),
            "--date",
            "2026-11-28",
            "--clock-start",
            "08:00:00",
            "--fps",
            "5",
            "--seated-threshold",
            "2",
            "--bin-minutes",
            "15",
            "--source-title",
            "Synthetic clip",
            "--source-url",
            "https://example.com/synthetic",
            "--source-license",
            "MIT",
        ]
    )

    assert exit_code == 0

    day_json_path = out_dir / "day.json"
    sqlite_path = out_dir / "seatwise.sqlite"
    mp4_path = out_dir / "annotated.mp4"
    gif_path = out_dir / "annotated.gif"

    assert day_json_path.exists()
    assert sqlite_path.exists()
    assert mp4_path.exists()
    assert mp4_path.stat().st_size > 0
    assert gif_path.exists()
    assert gif_path.stat().st_size > 0

    day = json.loads(day_json_path.read_text(encoding="utf-8"))
    jsonschema.validate(instance=day, schema=_load_schema())
    assert day["summary"]["entries"] == 1
    assert day["summary"]["unique_customers"] == 1
    assert day["meta"]["video"]["src"] == "video/annotated.mp4"
    assert day["meta"]["source"] == {
        "title": "Synthetic clip",
        "url": "https://example.com/synthetic",
        "license": "MIT",
    }
    assert len(day["visits"]) == 1
    assert day["visits"][0]["table"] == "t1"
    assert day["visits"][0]["seated_s"] >= 2.0

    # Annotated MP4 is browser-playable H.264 (avc1, yuv420p, +faststart) and preserves dimensions.
    raw_mp4 = mp4_path.read_bytes()
    assert b"avc1" in raw_mp4
    moov_pos = raw_mp4.find(b"moov")
    mdat_pos = raw_mp4.find(b"mdat")
    assert 0 <= moov_pos < mdat_pos

    with av.open(str(mp4_path)) as container:
        video_streams = [s for s in container.streams if s.type == "video"]
        assert len(video_streams) == 1
        vstream = video_streams[0]
        assert vstream.codec_context.name == "h264"
        assert vstream.codec_context.pix_fmt == "yuv420p"
        assert (vstream.width, vstream.height) == (320, 240)

    cap = cv2.VideoCapture(str(mp4_path))
    try:
        assert cap.isOpened()
        ok, first_frame = cap.read()
        assert ok
        assert first_frame.shape[:2] == (240, 320)
    finally:
        cap.release()

    # Annotated GIF is a valid 640px-wide animated GIF.
    with Image.open(gif_path) as img:
        assert img.format == "GIF"
        assert img.size[0] == 640
        assert getattr(img, "n_frames", 1) >= 2

    with closing(sqlite3.connect(sqlite_path)) as conn:
        visit_count = conn.execute("SELECT COUNT(*) FROM visits").fetchone()[0]
    assert visit_count == 1


def test_cli_run_no_video_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video_path = _write_synthetic_video(tmp_path / "synthetic.mp4")
    zones_path = _write_zones_yaml(tmp_path / "zones.yaml")
    out_dir = tmp_path / "out_novideo"

    monkeypatch.setattr(cli, "RfDetrDetector", _WhiteBoxDetector)

    exit_code = cli.main(
        [
            "run",
            str(video_path),
            "--zones",
            str(zones_path),
            "--out",
            str(out_dir),
            "--date",
            "2026-11-28",
            "--clock-start",
            "08:00:00",
            "--no-video",
        ]
    )

    assert exit_code == 0
    assert (out_dir / "day.json").exists()
    assert (out_dir / "seatwise.sqlite").exists()
    assert not (out_dir / "annotated.mp4").exists()
    assert not (out_dir / "annotated.gif").exists()


def test_cli_run_empty_video_valid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video_path = _write_synthetic_video(
        tmp_path / "quiet.mp4", duration_s=2.0, include_person=False
    )
    zones_path = _write_zones_yaml(tmp_path / "zones.yaml")
    out_dir = tmp_path / "out_quiet"

    monkeypatch.setattr(cli, "RfDetrDetector", _WhiteBoxDetector)

    exit_code = cli.main(
        [
            "run",
            str(video_path),
            "--zones",
            str(zones_path),
            "--out",
            str(out_dir),
            "--date",
            "2026-11-28",
            "--clock-start",
            "08:00:00",
            "--no-video",
        ]
    )

    assert exit_code == 0
    day = json.loads((out_dir / "day.json").read_text(encoding="utf-8"))
    jsonschema.validate(instance=day, schema=_load_schema())
    assert day["summary"]["entries"] == 0
    assert day["summary"]["median_visit_s"] == 0


def test_cli_run_zone_size_mismatch_fails_before_processing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    video_path = _write_synthetic_video(
        tmp_path / "small.mp4", width=320, height=240, duration_s=1.0
    )
    zones_path = _write_zones_yaml(tmp_path / "wrong_zones.yaml", frame_size=(1280, 720))
    out_dir = tmp_path / "out_err"

    called = False

    def _fail_if_called(*args: Any, **kwargs: Any) -> Any:
        nonlocal called
        called = True
        raise AssertionError("Detector must not be constructed on config mismatch")

    monkeypatch.setattr(cli, "RfDetrDetector", _fail_if_called)

    exit_code = cli.main(
        [
            "run",
            str(video_path),
            "--zones",
            str(zones_path),
            "--out",
            str(out_dir),
            "--date",
            "2026-11-28",
            "--clock-start",
            "08:00:00",
        ]
    )

    assert exit_code != 0
    assert not called
    err = capsys.readouterr().err
    assert "1280x720" in err
    assert "320x240" in err


def test_bytetrack_keeps_ids_and_recovers_short_occlusion() -> None:
    tracker = ByteTrack(frame_rate=5.0, lost_track_buffer=30)

    det_a = sv.Detections(
        xyxy=np.array([[10.0, 10.0, 50.0, 90.0], [200.0, 20.0, 240.0, 100.0]], dtype=np.float32),
        confidence=np.array([0.9, 0.85], dtype=np.float32),
        class_id=np.array([1, 1], dtype=int),
    )
    out1 = tracker.update_with_detections(det_a)
    assert out1.tracker_id is not None
    assert len(out1.tracker_id) == 2
    id1, id2 = int(out1.tracker_id[0]), int(out1.tracker_id[1])
    assert id1 != id2

    # Frame 2: track 1 temporarily disappears (occlusion), track 2 moves slightly
    det_b = sv.Detections(
        xyxy=np.array([[204.0, 22.0, 244.0, 102.0]], dtype=np.float32),
        confidence=np.array([0.88], dtype=np.float32),
        class_id=np.array([1], dtype=int),
    )
    out2 = tracker.update_with_detections(det_b)
    assert out2.tracker_id is not None
    assert list(out2.tracker_id) == [id2]

    # Frame 3: track 1 reappears nearby and keeps original track_id
    det_c = sv.Detections(
        xyxy=np.array([[14.0, 12.0, 54.0, 92.0], [208.0, 24.0, 248.0, 104.0]], dtype=np.float32),
        confidence=np.array([0.91, 0.87], dtype=np.float32),
        class_id=np.array([1, 1], dtype=int),
    )
    out3 = tracker.update_with_detections(det_c)
    assert out3.tracker_id is not None
    assert list(out3.tracker_id) == [id1, id2]


def test_run_video_caps_crops_at_ten(tmp_path: Path) -> None:
    video_path = _write_synthetic_video(tmp_path / "long.mp4", fps=10.0, duration_s=5.0)
    detector = _WhiteBoxDetector()

    observations, crops = run_video(video_path, detector, fps_sampled=10.0)

    assert len(observations) >= 40
    assert len(crops) == 1
    track_crops = next(iter(crops.values()))
    assert len(track_crops) == 10
    assert all(c.ndim == 3 and c.shape[0] > 0 and c.shape[1] > 0 for c in track_crops)


def test_rfdetr_detector_filters_person_and_points_rf_home(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class _StubModel:
        def __init__(self) -> None:
            captured["rf_home"] = os.environ.get("RF_HOME")

        def predict(
            self,
            image: np.ndarray,
            threshold: float = 0.5,
            include_source_image: bool = True,
        ) -> sv.Detections:
            captured["rgb_pixel"] = tuple(int(v) for v in image[0, 0])
            captured["threshold"] = threshold
            captured["include_source_image"] = include_source_image
            det = sv.Detections(
                xyxy=np.array(
                    [
                        [10.0, 10.0, 40.0, 80.0],
                        [50.0, 50.0, 90.0, 120.0],
                        [100.0, 10.0, 140.0, 80.0],
                    ],
                    dtype=np.float32,
                ),
                confidence=np.array([0.85, 0.90, 0.30], dtype=np.float32),
                class_id=np.array([1, 62, 1], dtype=int),
            )
            det.data["class_name"] = np.array(["person", "chair", "person"], dtype=object)
            return det

    weights_dir = tmp_path / "my_weights"
    monkeypatch.setattr(
        RfDetrDetector,
        "_resolve_model_class",
        staticmethod(lambda name: _StubModel),
    )

    prev_rf_home = os.environ.get("RF_HOME")
    detector = RfDetrDetector(model="base", conf=0.4, weights_dir=weights_dir)

    # BGR frame: B=10, G=20, R=30 -> RGB must be (30, 20, 10)
    bgr_frame = np.full((120, 160, 3), (10, 20, 30), dtype=np.uint8)
    result = detector(bgr_frame)

    assert weights_dir.is_dir()
    assert captured["rf_home"] == str(weights_dir.resolve())
    assert os.environ.get("RF_HOME") == prev_rf_home
    assert captured["rgb_pixel"] == (30, 20, 10)
    assert captured["threshold"] == pytest.approx(0.4)
    assert captured["include_source_image"] is False
    assert len(result) == 1
    assert np.allclose(result.xyxy[0], [10.0, 10.0, 40.0, 80.0])


def test_rfdetr_detector_rejects_invalid_args() -> None:
    with pytest.raises(ValueError, match="Unsupported RF-DETR model"):
        RfDetrDetector(model="giant")
    with pytest.raises(ValueError, match="Confidence threshold"):
        RfDetrDetector(conf=1.5)
    with pytest.raises(ValueError, match="NMS IoU threshold"):
        RfDetrDetector(nms_iou=0.0)


def test_rfdetr_detector_applies_nms(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class _DupModel:
        def predict(self, rgb: np.ndarray, threshold: float, include_source_image: bool):
            det = sv.Detections(
                xyxy=np.array(
                    [
                        [10.0, 10.0, 50.0, 90.0],
                        [12.0, 12.0, 52.0, 92.0],
                        [100.0, 10.0, 140.0, 90.0],
                    ],
                    dtype=np.float32,
                ),
                confidence=np.array([0.9, 0.7, 0.85], dtype=np.float32),
                class_id=np.array([1, 1, 1], dtype=int),
            )
            det.data["class_name"] = np.array(["person", "person", "person"], dtype=object)
            return det

    monkeypatch.setattr(
        RfDetrDetector,
        "_resolve_model_class",
        staticmethod(lambda name: _DupModel),
    )
    detector = RfDetrDetector(model="base", conf=0.4, nms_iou=0.5, weights_dir=tmp_path)
    result = detector(np.zeros((120, 160, 3), dtype=np.uint8))
    assert len(result) == 2
    assert np.allclose(result.xyxy[0], [10.0, 10.0, 50.0, 90.0])
    assert np.allclose(result.xyxy[1], [100.0, 10.0, 140.0, 90.0])


def test_annotator_counters_respect_hysteresis_and_seated_threshold(tmp_path: Path) -> None:
    cfg = CameraConfig(
        name="cam-test",
        frame_size=(320, 240),
        entrance=Line(a=(0.0, 80.0), b=(320.0, 80.0), inside=1),
        tables=[
            Table(
                id="t1",
                label="Table 1",
                seats=2,
                polygon=[(100.0, 140.0), (220.0, 140.0), (220.0, 220.0), (100.0, 220.0)],
            )
        ],
    )
    annotator = Annotator(
        cfg,
        tmp_path / "out.mp4",
        fps=5.0,
        seated_threshold_s=2.0,
        hysteresis_frames=3,
    )

    def _det_at_foot(y2: float, tid: int = 1) -> sv.Detections:
        det = sv.Detections(
            xyxy=np.array([[146.0, max(0.0, y2 - 48.0), 174.0, y2]], dtype=np.float32),
            confidence=np.array([0.9], dtype=np.float32),
            class_id=np.array([1], dtype=int),
        )
        det.tracker_id = np.array([tid], dtype=int)
        return det

    # Jitter across y=80 before settling inside for 3 frames -> 1 entry.
    for i, y2 in enumerate([60.0, 95.0, 65.0, 95.0, 100.0, 110.0]):
        occupied, in_store, seated, entries = annotator._update_counters(i * 0.2, _det_at_foot(y2))
    assert occupied == set()
    assert in_store == 1
    assert seated == 0
    assert entries == 1

    # Move into table t1 at t=2.0; not seated until t >= 4.0.
    occupied, in_store, seated, entries = annotator._update_counters(2.0, _det_at_foot(180.0))
    assert occupied == {"t1"}
    assert seated == 0
    assert entries == 1

    occupied, in_store, seated, entries = annotator._update_counters(4.0, _det_at_foot(180.0))
    assert occupied == {"t1"}
    assert in_store == 1
    assert seated == 1
    assert entries == 1
    annotator.close()


@pytest.mark.parametrize(
    "bad_flag",
    [
        ["--date", "2026-99-99"],
        ["--clock-start", "8:00:00"],
        ["--fps", "0"],
        ["--min-visit", "-1"],
        ["--hysteresis-frames", "0"],
        ["--reid-threshold", "1.2"],
    ],
)
def test_cli_run_rejects_invalid_flags_before_video(
    tmp_path: Path,
    bad_flag: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    base = [
        "run",
        str(tmp_path / "missing.mp4"),
        "--zones",
        str(tmp_path / "missing.yaml"),
        "--out",
        str(tmp_path / "out"),
        "--date",
        "2026-11-28",
        "--clock-start",
        "08:00:00",
    ]
    # Replace default flag when testing --date or --clock-start
    if bad_flag[0] in ("--date", "--clock-start"):
        idx = base.index(bad_flag[0])
        base[idx + 1] = bad_flag[1]
    else:
        base.extend(bad_flag)

    exit_code = cli.main(base)
    assert exit_code == 1
    assert "seatwise: error:" in capsys.readouterr().err


def test_annotator_pads_odd_dimensions_for_h264_yuv420p(tmp_path: Path) -> None:
    cfg = CameraConfig(
        name="cam-odd",
        frame_size=(321, 241),
        entrance=None,
        tables=[],
    )
    out_mp4 = tmp_path / "odd.mp4"
    with Annotator(cfg, out_mp4, fps=5.0) as annotator:
        frame = np.full((241, 321, 3), 30, dtype=np.uint8)
        annotator.write(0.0, frame, sv.Detections.empty())
        annotator.write(0.2, frame, sv.Detections.empty())

    with av.open(str(out_mp4)) as container:
        vstream = container.streams.video[0]
        assert vstream.codec_context.name == "h264"
        assert vstream.codec_context.pix_fmt == "yuv420p"
        assert (vstream.width, vstream.height) == (322, 242)


def test_bytetrack_stage2_low_conf_coasting_and_no_id_reuse() -> None:
    tracker = ByteTrack(frame_rate=30.0, lost_track_buffer=20)

    # Frame 1: high-conf detection starts track 1 (h = 100).
    d1 = sv.Detections(
        xyxy=np.array([[100.0, 100.0, 140.0, 200.0]], dtype=np.float32),
        confidence=np.array([0.9], dtype=np.float32),
    )
    r1 = tracker.update_with_detections(d1)
    assert list(r1.tracker_id) == [1]

    # Frame 2: low-conf detection (0.15 < 0.25) keeps active track 1 alive via Stage 2,
    # with a sharp symmetric height drop (cy=150, h=60 -> negative vh before occlusion).
    d2 = sv.Detections(
        xyxy=np.array([[100.0, 120.0, 140.0, 180.0]], dtype=np.float32),
        confidence=np.array([0.15], dtype=np.float32),
    )
    r2 = tracker.update_with_detections(d2)
    assert list(r2.tracker_id) == [1]

    # Frames 3-17 (15 lost frames <= 20): vh is zeroed while lost so box does not collapse,
    # allowing Track 1 to recover on Frame 18.
    for _ in range(15):
        tracker.update_with_detections(sv.Detections.empty())
    d_recover = sv.Detections(
        xyxy=np.array([[100.0, 120.0, 140.0, 180.0]], dtype=np.float32),
        confidence=np.array([0.92], dtype=np.float32),
    )
    r_recover = tracker.update_with_detections(d_recover)
    assert list(r_recover.tracker_id) == [1]

    # Exceed lost_track_buffer=20 (22 empty frames): track 1 expires and new ID 2 is issued.
    for _ in range(22):
        tracker.update_with_detections(sv.Detections.empty())
    r_new = tracker.update_with_detections(d_recover)
    assert list(r_new.tracker_id) == [2]


def test_run_video_variable_sampling_timestamps_and_crop_clipping(tmp_path: Path) -> None:
    video_path = _write_synthetic_video(
        tmp_path / "var.mp4", width=160, height=120, fps=10.0, duration_s=2.0, include_person=False
    )

    class _OutOfBoundsDetector:
        def __call__(self, frame: np.ndarray) -> sv.Detections:
            return sv.Detections(
                xyxy=np.array([[-25.0, -15.0, 40.0, 150.0]], dtype=np.float32),
                confidence=np.array([0.9], dtype=np.float32),
                class_id=np.array([1], dtype=int),
            )

    obs_sub, crops_sub = run_video(video_path, _OutOfBoundsDetector(), fps_sampled=2.0)
    assert [round(o.t, 4) for o in obs_sub] == [0.0, 0.5, 1.0, 1.5]
    tid = obs_sub[0].track_id
    assert all(c.shape == (120, 40, 3) for c in crops_sub[tid])

    obs_over, _ = run_video(video_path, _OutOfBoundsDetector(), fps_sampled=25.0)
    assert len(obs_over) == 20
    assert obs_over[0].t == pytest.approx(0.0)
    assert obs_over[-1].t == pytest.approx(1.9)
