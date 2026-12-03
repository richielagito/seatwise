"""Body-appearance re-identification and customer track merging."""

from __future__ import annotations

from collections.abc import Sequence

import cv2
import numpy as np

from seatwise.events import Visit

# ponytail: colour histogram ReID; swap in OSNet embeddings if merges are poor.
_H_BINS = 16
_S_BINS = 8
_EMBEDDING_DIM = _H_BINS * _S_BINS
_MAX_CROPS = 10


def appearance_embedding(crops: Sequence[np.ndarray]) -> np.ndarray:
    """Compute an L2-normalised HSV torso histogram averaged over up to 10 crops.

    Uses only the torso band (20-60% of crop height) so heads/faces and legs are
    excluded. Returns a 128-element float32 vector (16 H bins x 8 S bins), or a
    zero vector if no valid crops are provided.
    """
    valid = [c for c in crops if c.ndim == 3 and c.shape[0] > 0 and c.shape[1] > 0]
    if not valid:
        return np.zeros(_EMBEDDING_DIM, dtype=np.float32)

    if len(valid) > _MAX_CROPS:
        indices = np.linspace(0, len(valid) - 1, _MAX_CROPS, dtype=int)
        selected = [valid[int(i)] for i in indices]
    else:
        selected = valid

    hists: list[np.ndarray] = []
    for crop in selected:
        h = crop.shape[0]
        y0 = int(h * 0.2)
        y1 = int(h * 0.6)
        torso = crop[y0:y1, :] if y1 > y0 else crop

        hsv = cv2.cvtColor(torso, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [_H_BINS, _S_BINS], [0, 180, 0, 256])
        flat = hist.astype(np.float32).ravel()
        norm = float(np.linalg.norm(flat))
        if norm > 0.0:
            flat /= norm
        hists.append(flat)

    mean_hist = np.mean(hists, axis=0).astype(np.float32)
    mean_norm = float(np.linalg.norm(mean_hist))
    if mean_norm > 0.0:
        mean_hist /= mean_norm
    return mean_hist


def _spans_overlap(a: Visit, b: Visit) -> bool:
    """Return True when two visit time intervals strictly overlap."""
    return a.enter_t < b.exit_t and b.enter_t < a.exit_t


def _normalised_embedding(vec: np.ndarray) -> np.ndarray | None:
    arr = np.asarray(vec, dtype=np.float64).ravel()
    norm = float(np.linalg.norm(arr))
    if norm == 0.0 or not np.isfinite(norm):
        return None
    return arr / norm


def merge_customers(
    visits: list[Visit],
    embeddings: dict[int, np.ndarray],
    *,
    threshold: float = 0.85,
) -> dict[int, str]:
    """Map each visit's ``track_id`` to a customer ID (``"C-001"``, ...).

    Non-overlapping tracks with cosine similarity >= ``threshold`` are merged
    greedily in descending order of similarity using union-find, preventing
    transitive time-span overlaps within a customer cluster. Tracks without a
    valid embedding remain singletons. IDs are numbered in order of earliest
    ``enter_t``.
    """
    if not visits:
        return {}

    n = len(visits)
    unit_embs: list[np.ndarray | None] = []
    for visit in visits:
        raw = embeddings.get(visit.track_id)
        unit_embs.append(_normalised_embedding(raw) if raw is not None else None)

    candidates: list[tuple[float, int, int]] = []
    for i in range(n):
        ei = unit_embs[i]
        if ei is None:
            continue
        vi = visits[i]
        for j in range(i + 1, n):
            ej = unit_embs[j]
            if ej is None:
                continue
            vj = visits[j]
            if _spans_overlap(vi, vj):
                continue
            sim = float(np.dot(ei, ej))
            if sim >= threshold:
                candidates.append((sim, i, j))

    # Greedy merge in descending order of similarity with deterministic tie-breaking.
    candidates.sort(
        key=lambda item: (
            -item[0],
            min(visits[item[1]].enter_t, visits[item[2]].enter_t),
            min(visits[item[1]].track_id, visits[item[2]].track_id),
            max(visits[item[1]].track_id, visits[item[2]].track_id),
        )
    )

    parent = list(range(n))
    members: list[list[int]] = [[i] for i in range(n)]

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for _sim, i, j in candidates:
        ra, rb = _find(i), _find(j)
        if ra == rb:
            continue
        if any(_spans_overlap(visits[a], visits[b]) for a in members[ra] for b in members[rb]):
            continue
        if len(members[ra]) < len(members[rb]):
            ra, rb = rb, ra
        parent[rb] = ra
        members[ra].extend(members[rb])
        members[rb] = []

    clusters: list[tuple[float, int, list[int]]] = []
    for root, idxs in enumerate(members):
        if parent[root] != root or not idxs:
            continue
        first_enter = min(visits[k].enter_t for k in idxs)
        first_track = min(visits[k].track_id for k in idxs)
        clusters.append((first_enter, first_track, idxs))

    clusters.sort(key=lambda item: (item[0], item[1]))

    mapping: dict[int, str] = {}
    for customer_num, (_first_enter, _first_track, idxs) in enumerate(clusters, start=1):
        cid = f"C-{customer_num:03d}"
        for k in idxs:
            mapping[visits[k].track_id] = cid

    return mapping
