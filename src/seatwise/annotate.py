"""Video and GIF annotation for Seatwise detections, zones, and live counters."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from types import TracebackType
from typing import Any

import av
import cv2
import numpy as np
import supervision as sv
from PIL import Image

from seatwise.config import CameraConfig, Table
from seatwise.geometry import anchor, point_in_polygon, side_of_line

# Control-room calm palette (BGR for OpenCV)
_COLOR_AMBER_HEX = "#F59E0B"
_COLOR_AMBER_BGR = (11, 158, 245)
_COLOR_LINE_BGR = (129, 185, 16)
_COLOR_IDLE_TABLE_BGR = (160, 160, 168)
_COLOR_HUD_BG_BGR = (20, 20, 24)
_COLOR_HUD_BORDER_BGR = (72, 72, 82)
_COLOR_TEXT_LIGHT_BGR = (244, 244, 245)
_COLOR_TEXT_MUTED_BGR = (180, 180, 188)


@dataclass
class _DoorTrackerState:
    confirmed_side: int | None = None
    ever_confirmed_inside: bool = False
    saw_outside_before_inside: bool = False
    entered: bool = False
    run_side: int | None = None
    run_len: int = 0


@dataclass
class _TableStayState:
    table_id: str | None = None
    start_t: float = 0.0


def _find_table_id(point: tuple[float, float], tables: list[Table]) -> str | None:
    for table in tables:
        if point_in_polygon(point, table.polygon):
            return table.id
    return None


class Annotator:
    """Draws zones, tracked boxes, and live counters onto frames and exports MP4 + GIF."""

    def __init__(
        self,
        cfg: CameraConfig,
        out_mp4: Path,
        fps: float,
        *,
        seated_threshold_s: float = 60.0,
        hysteresis_frames: int = 3,
        gif_duration_s: float = 15.0,
        gif_width: int = 640,
        poster_path: Path | None = None,
    ) -> None:
        if fps <= 0:
            raise ValueError(f"fps must be > 0, got {fps}.")
        if gif_width <= 0:
            raise ValueError(f"gif_width must be > 0, got {gif_width}.")

        self.cfg = cfg
        self.out_mp4 = Path(out_mp4)
        self.fps = float(fps)
        self.seated_threshold_s = float(seated_threshold_s)
        self.hysteresis_frames = max(1, int(hysteresis_frames))
        self.gif_duration_s = float(gif_duration_s)
        self.gif_width = int(gif_width)
        self.poster_path = Path(poster_path) if poster_path is not None else None

        self._container: Any | None = None
        self._stream: Any | None = None
        self._closed = False
        self._poster_written = False

        self._entries = 0
        self._door_state: dict[int, _DoorTrackerState] = {}
        self._table_state: dict[int, _TableStayState] = {}

        self._gif_fps = min(self.fps, 10.0)
        self._next_gif_t = 0.0
        self._gif_frames: list[Image.Image] = []

        w, _h = cfg.frame_size
        thickness = max(1, int(round(w / 640.0 * 2)))
        text_scale = max(0.38, min(0.6, w / 1280.0 * 0.55))
        text_padding = max(3, int(round(w / 640.0 * 5)))
        self._box_annotator = sv.BoxAnnotator(
            color=sv.Color.from_hex(_COLOR_AMBER_HEX),
            thickness=thickness,
        )
        self._label_annotator = sv.LabelAnnotator(
            color=sv.Color.from_hex(_COLOR_AMBER_HEX),
            text_color=sv.Color.from_hex("#111114"),
            text_scale=text_scale,
            text_thickness=1,
            text_padding=text_padding,
            text_position=sv.Position.TOP_LEFT,
        )

    def __enter__(self) -> Annotator:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    @staticmethod
    def _select_h264_codec() -> str:
        for candidate in ("libx264", "libopenh264", "h264"):
            if candidate in av.codecs_available:
                return candidate
        raise RuntimeError(
            "No H.264 encoder available in PyAV (checked libx264, libopenh264, h264)."
        )

    def _ensure_writer(self, frame_shape: tuple[int, int]) -> tuple[Any, Any]:
        if self._container is not None and self._stream is not None:
            return self._container, self._stream

        h, w = frame_shape
        even_w = w + (w % 2)
        even_h = h + (h % 2)
        codec_name = self._select_h264_codec()
        rate = Fraction(self.fps).limit_denominator(10000)
        if rate <= 0:
            raise ValueError(f"fps must be > 0, got {self.fps}.")

        self.out_mp4.parent.mkdir(parents=True, exist_ok=True)
        container = av.open(str(self.out_mp4), mode="w", options={"movflags": "+faststart"})
        try:
            stream = container.add_stream(codec_name, rate=rate)
            stream.width = even_w
            stream.height = even_h
            stream.pix_fmt = "yuv420p"
            if codec_name == "libx264":
                stream.options = {"crf": "23", "preset": "veryfast"}
        except Exception:
            container.close()
            raise

        self._container = container
        self._stream = stream
        return container, stream

    def _update_door_state(self, track_id: int, point: tuple[float, float]) -> int:
        entrance = self.cfg.entrance
        if entrance is None:
            return 1

        side = side_of_line(point, entrance.a, entrance.b)
        state = self._door_state.setdefault(track_id, _DoorTrackerState())
        inside_side = entrance.inside
        outside_side = -inside_side

        if side == 0:
            state.run_side = None
            state.run_len = 0
            return side

        if side == outside_side and not state.ever_confirmed_inside:
            state.saw_outside_before_inside = True

        if side == state.run_side:
            state.run_len += 1
        else:
            state.run_side = side
            state.run_len = 1

        if state.run_len >= self.hysteresis_frames and state.confirmed_side != side:
            state.confirmed_side = side
            if side == inside_side:
                if not state.ever_confirmed_inside and state.saw_outside_before_inside:
                    if not state.entered:
                        state.entered = True
                        self._entries += 1
                state.ever_confirmed_inside = True

        return side

    def _update_counters(
        self, t: float, detections: sv.Detections
    ) -> tuple[set[str], int, int, int]:
        occupied_tables: set[str] = set()
        in_store = 0
        seated = 0

        if len(detections) == 0:
            return occupied_tables, in_store, seated, self._entries

        track_ids = (
            [int(tid) for tid in detections.tracker_id]
            if detections.tracker_id is not None
            else list(range(len(detections)))
        )

        for bbox_arr, tid in zip(detections.xyxy, track_ids, strict=True):
            bbox = (
                float(bbox_arr[0]),
                float(bbox_arr[1]),
                float(bbox_arr[2]),
                float(bbox_arr[3]),
            )
            foot = anchor(bbox)

            side = self._update_door_state(tid, foot)
            if self.cfg.entrance is None or side != -self.cfg.entrance.inside:
                in_store += 1

            table_id = _find_table_id(foot, self.cfg.tables)
            if table_id is not None:
                occupied_tables.add(table_id)

            stay = self._table_state.setdefault(tid, _TableStayState(table_id=table_id, start_t=t))
            if stay.table_id != table_id:
                stay.table_id = table_id
                stay.start_t = t

            if table_id is not None and (t - stay.start_t) >= self.seated_threshold_s:
                seated += 1

        return occupied_tables, in_store, seated, self._entries

    def _draw_zones(self, canvas: np.ndarray, occupied_tables: set[str]) -> np.ndarray:
        overlay = canvas.copy()
        has_fill = False
        font_scale = max(0.35, min(0.55, canvas.shape[1] / 1280.0 * 0.5))

        for table in self.cfg.tables:
            pts = np.array(table.polygon, dtype=np.int32).reshape((-1, 1, 2))
            occupied = table.id in occupied_tables
            if occupied:
                cv2.fillPoly(overlay, [pts], _COLOR_AMBER_BGR)
                has_fill = True

        if has_fill:
            canvas = cv2.addWeighted(overlay, 0.28, canvas, 0.72, 0.0)

        for table in self.cfg.tables:
            pts = np.array(table.polygon, dtype=np.int32).reshape((-1, 1, 2))
            occupied = table.id in occupied_tables
            border_color = _COLOR_AMBER_BGR if occupied else _COLOR_IDLE_TABLE_BGR
            cv2.polylines(
                canvas,
                [pts],
                isClosed=True,
                color=border_color,
                thickness=2 if occupied else 1,
                lineType=cv2.LINE_AA,
            )

            cx = int(round(sum(p[0] for p in table.polygon) / len(table.polygon)))
            cy = int(round(sum(p[1] for p in table.polygon) / len(table.polygon)))
            (tw, th), _ = cv2.getTextSize(table.label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
            h_img, w_img = canvas.shape[:2]
            tx = min(max(4, cx - tw // 2), max(4, w_img - tw - 4))
            ty = min(max(th + 4, cy + th // 2), max(th + 4, h_img - 4))
            cv2.putText(
                canvas,
                table.label,
                (tx, ty),
                cv2.FONT_HERSHEY_SIMPLEX,
                font_scale,
                _COLOR_TEXT_LIGHT_BGR if occupied else _COLOR_TEXT_MUTED_BGR,
                1,
                cv2.LINE_AA,
            )

        if self.cfg.entrance is not None:
            pa = (int(round(self.cfg.entrance.a[0])), int(round(self.cfg.entrance.a[1])))
            pb = (int(round(self.cfg.entrance.b[0])), int(round(self.cfg.entrance.b[1])))
            cv2.line(canvas, pa, pb, _COLOR_LINE_BGR, thickness=2, lineType=cv2.LINE_AA)
            (ew, eh), _ = cv2.getTextSize("ENTRANCE", cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
            h_img, w_img = canvas.shape[:2]
            ex = min(max(4, (pa[0] + pb[0]) // 2 - ew // 2), max(4, w_img - ew - 4))
            ey = min(max(eh + 4, (pa[1] + pb[1]) // 2 - 6), max(eh + 4, h_img - 4))
            cv2.putText(
                canvas,
                "ENTRANCE",
                (ex, ey),
                cv2.FONT_HERSHEY_SIMPLEX,
                font_scale,
                _COLOR_LINE_BGR,
                1,
                cv2.LINE_AA,
            )

        return canvas

    def _draw_counter_box(
        self, canvas: np.ndarray, in_store: int, seated: int, entries: int
    ) -> np.ndarray:
        h, w = canvas.shape[:2]
        scale = max(0.38, min(0.6, w / 1280.0 * 0.55))
        line_h = max(16, int(round(24 * scale / 0.5)))
        pad = max(8, int(round(12 * scale / 0.5)))
        box_w = min(w - 16, max(126, int(round(190 * scale / 0.5))))
        box_h = min(h - 16, pad * 2 + line_h * 3)
        x0, y0 = 8, 8
        x1, y1 = x0 + box_w, y0 + box_h

        overlay = canvas.copy()
        cv2.rectangle(overlay, (x0, y0), (x1, y1), _COLOR_HUD_BG_BGR, thickness=-1)
        canvas = cv2.addWeighted(overlay, 0.78, canvas, 0.22, 0.0)
        cv2.rectangle(canvas, (x0, y0), (x1, y1), _COLOR_HUD_BORDER_BGR, thickness=1)

        rows = (
            ("In store", str(in_store), _COLOR_TEXT_LIGHT_BGR),
            ("Seated", str(seated), _COLOR_AMBER_BGR),
            ("Entries", str(entries), _COLOR_TEXT_LIGHT_BGR),
        )
        for idx, (label, value, val_color) in enumerate(rows):
            baseline_y = y0 + pad + (idx + 1) * line_h - max(3, line_h // 5)
            cv2.putText(
                canvas,
                label,
                (x0 + pad, baseline_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                scale,
                _COLOR_TEXT_MUTED_BGR,
                1,
                cv2.LINE_AA,
            )
            (tw, _th), _ = cv2.getTextSize(value, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
            cv2.putText(
                canvas,
                value,
                (x1 - pad - tw, baseline_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                scale,
                val_color,
                1,
                cv2.LINE_AA,
            )

        return canvas

    def annotate_frame(
        self, t: float, frame: np.ndarray, detections: sv.Detections
    ) -> np.ndarray:
        """Render zones, boxes, track IDs, and live counters onto a copy of ``frame``."""
        occupied_tables, in_store, seated, entries = self._update_counters(t, detections)
        canvas = self._draw_zones(frame.copy(), occupied_tables)

        if len(detections) > 0:
            labels = (
                [f"#{int(tid)}" for tid in detections.tracker_id]
                if detections.tracker_id is not None
                else [f"#{i + 1}" for i in range(len(detections))]
            )
            canvas = self._box_annotator.annotate(scene=canvas, detections=detections)
            canvas = self._label_annotator.annotate(
                scene=canvas, detections=detections, labels=labels
            )

        return self._draw_counter_box(canvas, in_store, seated, entries)

    def write(self, t: float, frame: np.ndarray, detections: sv.Detections) -> None:
        """Annotate ``frame`` and append it to the MP4 (and GIF buffer for the first 15 s)."""
        if self._closed:
            raise RuntimeError("Cannot write to a closed Annotator.")

        annotated = self.annotate_frame(t, frame, detections)
        h, w = annotated.shape[:2]
        container, stream = self._ensure_writer((h, w))
        mp4_frame = (
            cv2.copyMakeBorder(annotated, 0, h % 2, 0, w % 2, cv2.BORDER_REPLICATE)
            if (h % 2 != 0 or w % 2 != 0)
            else annotated
        )
        video_frame = av.VideoFrame.from_ndarray(mp4_frame, format="bgr24")
        for packet in stream.encode(video_frame):
            container.mux(packet)

        if self.poster_path is not None and not self._poster_written:
            self.poster_path.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(self.poster_path), annotated)
            self._poster_written = True

        if t <= self.gif_duration_s + 1e-9 and t + 1e-9 >= self._next_gif_t:
            h, w = annotated.shape[:2]
            target_h = max(2, int(round(h * self.gif_width / w)))
            resized = cv2.resize(
                annotated, (self.gif_width, target_h), interpolation=cv2.INTER_AREA
            )
            rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            palettized = Image.fromarray(rgb).quantize(
                colors=128,
                method=Image.Quantize.FASTOCTREE,
                dither=Image.Dither.NONE,
            )
            self._gif_frames.append(palettized)
            while self._next_gif_t <= t + 1e-9:
                self._next_gif_t += 1.0 / self._gif_fps

    def __call__(self, t: float, frame: np.ndarray, detections: sv.Detections) -> None:
        self.write(t, frame, detections)

    def close(self) -> None:
        """Finalize the MP4 file and write the 640px preview GIF next to it."""
        if self._closed:
            return
        self._closed = True

        if self._container is not None:
            container = self._container
            stream = self._stream
            self._container = None
            self._stream = None
            try:
                if stream is not None:
                    for packet in stream.encode():
                        container.mux(packet)
            finally:
                container.close()

        if self._gif_frames:
            gif_path = self.out_mp4.with_suffix(".gif")
            gif_path.parent.mkdir(parents=True, exist_ok=True)
            duration_ms = max(20, int(round(1000.0 / self._gif_fps)))
            first, *rest = self._gif_frames
            first.save(
                gif_path,
                save_all=True,
                append_images=rest,
                duration=duration_ms,
                loop=0,
                optimize=True,
            )
            self._gif_frames.clear()
