"""Vision layer: person detection (RF-DETR), ByteTrack tracking, and video sampling."""

from __future__ import annotations

import os
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np
import supervision as sv
from scipy.optimize import linear_sum_assignment

from seatwise.events import Observation

_COCO_PERSON_CLASS_ID = 1
_MAX_CROPS_PER_TRACK = 10

_MODEL_VARIANT_ATTRS: dict[str, str] = {
    "base": "RFDETRBase",
    "nano": "RFDETRNano",
    "small": "RFDETRSmall",
    "medium": "RFDETRMedium",
    "large": "RFDETRLarge",
}


class Detector(Protocol):
    """Callable person detector taking a BGR frame and returning ``sv.Detections``."""

    def __call__(self, frame: np.ndarray) -> sv.Detections: ...


class RfDetrDetector:
    """RF-DETR person detector with lazy weight loading into ``weights_dir``."""

    def __init__(
        self,
        model: str = "base",
        conf: float = 0.4,
        weights_dir: Path = Path("weights"),
        nms_iou: float = 0.5,
    ) -> None:
        normalized = model.strip().lower()
        if normalized not in _MODEL_VARIANT_ATTRS:
            supported = ", ".join(sorted(_MODEL_VARIANT_ATTRS))
            raise ValueError(f"Unsupported RF-DETR model {model!r}; expected one of: {supported}.")
        if not (0.0 <= conf <= 1.0):
            raise ValueError(f"Confidence threshold must be in [0, 1], got {conf}.")
        if not (0.0 < nms_iou <= 1.0):
            raise ValueError(f"NMS IoU threshold must be in (0, 1], got {nms_iou}.")

        self.model_name = normalized
        self.conf = float(conf)
        self.nms_iou = float(nms_iou)
        self.weights_dir = Path(weights_dir)
        self.name = f"RF-DETR {normalized}"
        self._model: Any | None = None

    @staticmethod
    def _resolve_model_class(model_name: str) -> type[Any]:
        import rfdetr

        attr = _MODEL_VARIANT_ATTRS[model_name]
        return getattr(rfdetr, attr)

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model

        resolved_dir = self.weights_dir.resolve()
        resolved_dir.mkdir(parents=True, exist_ok=True)
        model_cls = self._resolve_model_class(self.model_name)

        prev_rf_home = os.environ.get("RF_HOME")
        os.environ["RF_HOME"] = str(resolved_dir)
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=DeprecationWarning, module=r"rfdetr\..*")
                warnings.filterwarnings("ignore", category=FutureWarning, module=r"rfdetr\..*")
                warnings.filterwarnings(
                    "ignore", category=FutureWarning, message=r".*RFDETRSmall.*"
                )
                self._model = model_cls()
        finally:
            if prev_rf_home is None:
                os.environ.pop("RF_HOME", None)
            else:
                os.environ["RF_HOME"] = prev_rf_home

        return self._model

    def __call__(self, frame: np.ndarray) -> sv.Detections:
        model = self._ensure_model()
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        detections = model.predict(rgb, threshold=self.conf, include_source_image=False)

        if len(detections) == 0:
            return detections

        if "class_name" in detections.data:
            names = np.asarray(detections.data["class_name"])
            mask = names == "person"
        elif detections.class_id is not None:
            mask = np.asarray(detections.class_id) == _COCO_PERSON_CLASS_ID
        else:
            mask = np.zeros(len(detections), dtype=bool)

        if detections.confidence is not None:
            mask = mask & (np.asarray(detections.confidence) >= self.conf)

        filtered = detections[mask]
        if len(filtered) > 1 and self.nms_iou < 1.0:
            filtered = filtered.with_nms(threshold=self.nms_iou, class_agnostic=True)
        return filtered


class _KalmanBoxFilter:
    """Constant-velocity Kalman filter for ``[cx, cy, a, h, vx, vy, va, vh]``."""

    def __init__(self) -> None:
        ndim = 4
        dt = 1.0
        self._motion_mat = np.eye(2 * ndim, dtype=np.float64)
        for i in range(ndim):
            self._motion_mat[i, ndim + i] = dt
        self._update_mat = np.eye(ndim, 2 * ndim, dtype=np.float64)
        self._std_weight_pos = 1.0 / 20.0
        self._std_weight_vel = 1.0 / 160.0

    def initiate(self, measurement: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        mean = np.concatenate([measurement, np.zeros(4, dtype=np.float64)])
        h = max(float(measurement[3]), 1.0)
        std = np.array(
            [
                2.0 * self._std_weight_pos * h,
                2.0 * self._std_weight_pos * h,
                1e-2,
                2.0 * self._std_weight_pos * h,
                10.0 * self._std_weight_vel * h,
                10.0 * self._std_weight_vel * h,
                1e-5,
                10.0 * self._std_weight_vel * h,
            ],
            dtype=np.float64,
        )
        covariance = np.diag(np.square(std))
        return mean, covariance

    def predict(
        self, mean: np.ndarray, covariance: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        h = max(float(mean[3]), 1.0)
        std_pos = [
            self._std_weight_pos * h,
            self._std_weight_pos * h,
            1e-2,
            self._std_weight_pos * h,
        ]
        std_vel = [
            self._std_weight_vel * h,
            self._std_weight_vel * h,
            1e-5,
            self._std_weight_vel * h,
        ]
        motion_cov = np.diag(np.square(np.r_[std_pos, std_vel]))
        next_mean = self._motion_mat @ mean
        next_cov = self._motion_mat @ covariance @ self._motion_mat.T + motion_cov
        return next_mean, next_cov

    def update(
        self,
        mean: np.ndarray,
        covariance: np.ndarray,
        measurement: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        h = max(float(mean[3]), 1.0)
        std = np.array(
            [
                self._std_weight_pos * h,
                self._std_weight_pos * h,
                1e-1,
                self._std_weight_pos * h,
            ],
            dtype=np.float64,
        )
        innovation_cov = np.diag(np.square(std))

        proj_mean = self._update_mat @ mean
        proj_cov = self._update_mat @ covariance @ self._update_mat.T + innovation_cov
        reg_proj_cov = proj_cov + 1e-6 * np.eye(4, dtype=np.float64)

        kalman_gain = np.linalg.solve(reg_proj_cov, self._update_mat @ covariance).T
        innovation = measurement - proj_mean
        new_mean = mean + kalman_gain @ innovation
        new_cov = covariance - kalman_gain @ reg_proj_cov @ kalman_gain.T
        return new_mean, new_cov


def _xyxy_to_xyah(xyxy: np.ndarray) -> np.ndarray:
    x1, y1, x2, y2 = (float(v) for v in xyxy)
    w = max(x2 - x1, 1.0)
    h = max(y2 - y1, 1.0)
    return np.array([x1 + w / 2.0, y1 + h / 2.0, w / h, h], dtype=np.float64)


def _xyah_to_xyxy(state: np.ndarray) -> np.ndarray:
    cx, cy, a, h = (float(v) for v in state[:4])
    h = max(h, 1.0)
    w = max(a * h, 1.0)
    return np.array([cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0], dtype=np.float32)


def _iou_matrix(boxes_a: np.ndarray, boxes_b: np.ndarray) -> np.ndarray:
    if len(boxes_a) == 0 or len(boxes_b) == 0:
        return np.zeros((len(boxes_a), len(boxes_b)), dtype=np.float64)

    a = boxes_a[:, None, :].astype(np.float64)
    b = boxes_b[None, :, :].astype(np.float64)

    ix1 = np.maximum(a[:, :, 0], b[:, :, 0])
    iy1 = np.maximum(a[:, :, 1], b[:, :, 1])
    ix2 = np.minimum(a[:, :, 2], b[:, :, 2])
    iy2 = np.minimum(a[:, :, 3], b[:, :, 3])

    inter = np.maximum(0.0, ix2 - ix1) * np.maximum(0.0, iy2 - iy1)
    area_a = np.maximum(0.0, a[:, :, 2] - a[:, :, 0]) * np.maximum(0.0, a[:, :, 3] - a[:, :, 1])
    area_b = np.maximum(0.0, b[:, :, 2] - b[:, :, 0]) * np.maximum(0.0, b[:, :, 3] - b[:, :, 1])
    union = area_a + area_b - inter
    return np.where(union > 0.0, inter / union, 0.0)


@dataclass
class _Track:
    track_id: int
    mean: np.ndarray
    covariance: np.ndarray
    score: float
    frame_id: int
    state: str = "tracked"

    @property
    def xyxy(self) -> np.ndarray:
        return _xyah_to_xyxy(self.mean)


class ByteTrack:
    """Two-stage ByteTrack multi-object tracker operating on ``sv.Detections``.

    ``supervision>=0.31`` removed ``sv.ByteTrack`` (deprecated in ``0.28``), while
    Roboflow's ``trackers`` package pulls in non-headless ``opencv-python`` and (in
    ``2.7.1+``) conflicts with ``rfdetr``'s ``pyDeprecate<0.10`` pin. This self-contained
    implementation preserves ``update_with_detections`` using NumPy and SciPy.
    """

    def __init__(
        self,
        *,
        track_activation_threshold: float = 0.25,
        lost_track_buffer: int = 30,
        minimum_matching_threshold: float = 0.8,
        frame_rate: float = 30.0,
        low_conf_threshold: float = 0.1,
    ) -> None:
        self.track_activation_threshold = float(track_activation_threshold)
        self.minimum_matching_threshold = float(minimum_matching_threshold)
        self.low_conf_threshold = float(low_conf_threshold)
        self.max_time_lost = max(1, int(round(frame_rate / 30.0 * lost_track_buffer)))

        self._kf = _KalmanBoxFilter()
        self._frame_id = 0
        self._next_id = 1
        self._tracked: list[_Track] = []
        self._lost: list[_Track] = []

    @staticmethod
    def _associate(
        tracks: list[_Track],
        det_xyxy: np.ndarray,
        max_cost: float,
    ) -> tuple[list[tuple[int, int]], list[int], list[int]]:
        if not tracks or len(det_xyxy) == 0:
            return [], list(range(len(tracks))), list(range(len(det_xyxy)))

        track_boxes = np.stack([t.xyxy for t in tracks], axis=0)
        cost = 1.0 - _iou_matrix(track_boxes, det_xyxy)
        row_ind, col_ind = linear_sum_assignment(cost)

        matches: list[tuple[int, int]] = []
        matched_tracks: set[int] = set()
        matched_dets: set[int] = set()
        for r, c in zip(row_ind, col_ind, strict=True):
            if cost[r, c] <= max_cost and cost[r, c] < 1.0:
                matches.append((int(r), int(c)))
                matched_tracks.add(int(r))
                matched_dets.add(int(c))

        unmatched_tracks = [i for i in range(len(tracks)) if i not in matched_tracks]
        unmatched_dets = [i for i in range(len(det_xyxy)) if i not in matched_dets]
        return matches, unmatched_tracks, unmatched_dets

    def update_with_detections(self, detections: sv.Detections) -> sv.Detections:
        """Associate ``detections`` with active tracks and return tracked detections."""
        self._frame_id += 1

        for track in self._tracked:
            track.mean, track.covariance = self._kf.predict(track.mean, track.covariance)
        for track in self._lost:
            track.mean[7] = 0.0
            track.mean, track.covariance = self._kf.predict(track.mean, track.covariance)

        valid_mask = (
            (
                np.isfinite(detections.xyxy).all(axis=1)
                & (detections.xyxy[:, 2] > detections.xyxy[:, 0])
                & (detections.xyxy[:, 3] > detections.xyxy[:, 1])
            )
            if len(detections) > 0
            else np.array([], dtype=bool)
        )
        valid_indices = np.flatnonzero(valid_mask)

        if len(valid_indices) == 0:
            for track in self._tracked:
                track.state = "lost"
                self._lost.append(track)
            self._tracked = []
            self._lost = [
                t for t in self._lost if self._frame_id - t.frame_id <= self.max_time_lost
            ]
            empty = sv.Detections.empty()
            empty.tracker_id = np.array([], dtype=int)
            return empty

        if detections.confidence is not None:
            raw_scores = np.asarray(detections.confidence, dtype=np.float64)
            scores = np.where(valid_mask & np.isfinite(raw_scores), raw_scores, -1.0)
        else:
            scores = np.where(valid_mask, 1.0, -1.0)

        high_indices = np.flatnonzero(scores >= self.track_activation_threshold)
        low_indices = np.flatnonzero(
            (scores >= self.low_conf_threshold) & (scores < self.track_activation_threshold)
        )

        # Stage 1: associate tracked + lost tracks with high-confidence detections.
        pool = self._tracked + self._lost
        high_xyxy = detections.xyxy[high_indices] if len(high_indices) else np.empty((0, 4))
        matches1, unmatched_pool, unmatched_high = self._associate(
            pool, high_xyxy, self.minimum_matching_threshold
        )

        kept_det_indices: list[int] = []
        kept_track_ids: list[int] = []
        next_tracked: list[_Track] = []
        next_lost: list[_Track] = []

        for pool_idx, hi_pos in matches1:
            track = pool[pool_idx]
            det_idx = int(high_indices[hi_pos])
            measurement = _xyxy_to_xyah(detections.xyxy[det_idx])
            track.mean, track.covariance = self._kf.update(
                track.mean, track.covariance, measurement
            )
            track.score = float(scores[det_idx])
            track.frame_id = self._frame_id
            track.state = "tracked"
            next_tracked.append(track)
            kept_det_indices.append(det_idx)
            kept_track_ids.append(track.track_id)

        # Stage 2: associate remaining previously-tracked targets with low-confidence detections.
        remaining_tracked = [pool[i] for i in unmatched_pool if pool[i].state == "tracked"]
        remaining_lost = [pool[i] for i in unmatched_pool if pool[i].state == "lost"]

        low_xyxy = detections.xyxy[low_indices] if len(low_indices) else np.empty((0, 4))
        matches2, unmatched_rem_tracked, _ = self._associate(remaining_tracked, low_xyxy, 0.5)

        for trk_idx, lo_pos in matches2:
            track = remaining_tracked[trk_idx]
            det_idx = int(low_indices[lo_pos])
            measurement = _xyxy_to_xyah(detections.xyxy[det_idx])
            track.mean, track.covariance = self._kf.update(
                track.mean, track.covariance, measurement
            )
            track.score = float(scores[det_idx])
            track.frame_id = self._frame_id
            track.state = "tracked"
            next_tracked.append(track)
            kept_det_indices.append(det_idx)
            kept_track_ids.append(track.track_id)

        for trk_idx in unmatched_rem_tracked:
            track = remaining_tracked[trk_idx]
            track.state = "lost"
            next_lost.append(track)

        for track in remaining_lost:
            if self._frame_id - track.frame_id <= self.max_time_lost:
                next_lost.append(track)

        # Activate new tracks for unmatched high-confidence detections.
        for hi_pos in unmatched_high:
            det_idx = int(high_indices[hi_pos])
            measurement = _xyxy_to_xyah(detections.xyxy[det_idx])
            mean, cov = self._kf.initiate(measurement)
            track = _Track(
                track_id=self._next_id,
                mean=mean,
                covariance=cov,
                score=float(scores[det_idx]),
                frame_id=self._frame_id,
                state="tracked",
            )
            self._next_id += 1
            next_tracked.append(track)
            kept_det_indices.append(det_idx)
            kept_track_ids.append(track.track_id)

        self._tracked = next_tracked
        self._lost = [t for t in next_lost if self._frame_id - t.frame_id <= self.max_time_lost]

        if not kept_det_indices:
            empty = sv.Detections.empty()
            empty.tracker_id = np.array([], dtype=int)
            return empty

        # Preserve original detection order for deterministic output.
        order = sorted(range(len(kept_det_indices)), key=kept_det_indices.__getitem__)
        ordered_det_indices = [kept_det_indices[i] for i in order]
        ordered_track_ids = [kept_track_ids[i] for i in order]

        result = detections[ordered_det_indices]
        result.tracker_id = np.array(ordered_track_ids, dtype=int)
        return result


class _CropSampler:
    """Bounded O(1)-memory sampler collecting up to ``max_crops`` evenly spaced crops."""

    def __init__(self, max_crops: int = _MAX_CROPS_PER_TRACK) -> None:
        self._max_crops = max_crops
        self._stride = 1
        self._seen = 0
        self._crops: list[np.ndarray] = []

    def add(self, crop: np.ndarray) -> None:
        if self._seen % self._stride == 0:
            self._crops.append(crop.copy())
            if len(self._crops) >= 2 * self._max_crops:
                self._crops = self._crops[::2]
                self._stride *= 2
        self._seen += 1

    def finalize(self) -> list[np.ndarray]:
        if len(self._crops) <= self._max_crops:
            return list(self._crops)
        indices = np.linspace(0, len(self._crops) - 1, self._max_crops, dtype=int)
        return [self._crops[int(i)] for i in indices]


def probe_video(path: Path) -> tuple[tuple[int, int], float, int]:
    """Return ``((width, height), fps, frame_count)`` for ``path``."""
    video_path = Path(path)
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        cap.release()
        raise ValueError(f"Could not open video file: {video_path}")
    try:
        width = int(round(cap.get(cv2.CAP_PROP_FRAME_WIDTH)))
        height = int(round(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        frame_count = int(round(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
    finally:
        cap.release()

    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid video frame dimensions {width}x{height} in {video_path}")
    return (width, height), fps, max(frame_count, 0)


def run_video(
    path: Path,
    detector: Detector,
    *,
    fps_sampled: float = 5,
    on_frame: Callable[[float, np.ndarray, sv.Detections], None] | None = None,
) -> tuple[list[Observation], dict[int, list[np.ndarray]]]:
    """Sample frames at ``fps_sampled``, track people with ByteTrack, and collect crops."""
    if fps_sampled <= 0:
        raise ValueError(f"fps_sampled must be > 0, got {fps_sampled}.")

    video_path = Path(path)
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        cap.release()
        raise ValueError(f"Could not open video file: {video_path}")

    observations: list[Observation] = []
    samplers: dict[int, _CropSampler] = {}

    try:
        video_fps = float(cap.get(cv2.CAP_PROP_FPS))
        if not np.isfinite(video_fps) or video_fps <= 0.0:
            video_fps = float(fps_sampled)

        effective_fps = min(video_fps, float(fps_sampled))
        step = video_fps / effective_fps
        tracker = ByteTrack(frame_rate=effective_fps)

        frame_idx = 0
        next_sample = 0.0

        while True:
            ok, frame = cap.read()
            if not ok:
                break

            if frame_idx + 1e-9 >= next_sample:
                t = frame_idx / video_fps
                raw = detector(frame)
                tracked = tracker.update_with_detections(raw)

                h, w = frame.shape[:2]
                if tracked.tracker_id is not None and len(tracked) > 0:
                    for bbox_arr, raw_tid in zip(tracked.xyxy, tracked.tracker_id, strict=True):
                        tid = int(raw_tid)
                        x1, y1, x2, y2 = (float(v) for v in bbox_arr)
                        observations.append(Observation(t=t, track_id=tid, bbox=(x1, y1, x2, y2)))

                        ix1 = max(0, min(w, int(round(x1))))
                        iy1 = max(0, min(h, int(round(y1))))
                        ix2 = max(0, min(w, int(round(x2))))
                        iy2 = max(0, min(h, int(round(y2))))
                        if ix2 > ix1 and iy2 > iy1:
                            sampler = samplers.setdefault(tid, _CropSampler())
                            sampler.add(frame[iy1:iy2, ix1:ix2])

                if on_frame is not None:
                    on_frame(t, frame, tracked)

                while next_sample <= frame_idx + 1e-9:
                    next_sample += step

            frame_idx += 1
    finally:
        cap.release()

    crops_by_track = {tid: sampler.finalize() for tid, sampler in samplers.items()}
    return observations, crops_by_track
