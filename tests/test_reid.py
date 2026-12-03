"""Unit tests for appearance-based re-identification and customer merging."""

from __future__ import annotations

import numpy as np
import pytest

from seatwise.events import Visit
from seatwise.reid import appearance_embedding, merge_customers


def _visit(track_id: int, enter_t: float, exit_t: float) -> Visit:
    return Visit(
        track_id=track_id,
        enter_t=enter_t,
        exit_t=exit_t,
        entered_via_door=True,
        exited_via_door=False,
        seated_s=0.0,
        table_id=None,
        table_s={},
    )


def _unit_vec(values: list[float]) -> np.ndarray:
    arr = np.asarray(values, dtype=np.float32)
    return arr / np.linalg.norm(arr)


def test_identical_nonoverlapping_merge() -> None:
    visits = [_visit(1, 0.0, 100.0), _visit(2, 200.0, 300.0)]
    emb = _unit_vec([1.0, 2.0, 3.0, 4.0])
    embeddings = {1: emb.copy(), 2: emb.copy()}

    mapping = merge_customers(visits, embeddings)

    assert mapping == {1: "C-001", 2: "C-001"}


def test_overlapping_never_merge() -> None:
    visits = [_visit(1, 0.0, 100.0), _visit(2, 50.0, 150.0)]
    emb = _unit_vec([1.0, 0.0, 0.0, 0.0])
    embeddings = {1: emb.copy(), 2: emb.copy()}

    mapping = merge_customers(visits, embeddings)

    assert len(set(mapping.values())) == 2
    assert mapping[1] != mapping[2]


def test_dissimilar_stay_apart() -> None:
    visits = [_visit(1, 0.0, 100.0), _visit(2, 200.0, 300.0)]
    embeddings = {
        1: _unit_vec([1.0, 0.0, 0.0, 0.0]),
        2: _unit_vec([0.0, 1.0, 0.0, 0.0]),
    }

    mapping = merge_customers(visits, embeddings)

    assert mapping == {1: "C-001", 2: "C-002"}


def test_ids_ordered_by_first_entry() -> None:
    # Visits given out of chronological order; track 20 enters earliest.
    visits = [
        _visit(10, 300.0, 400.0),
        _visit(20, 50.0, 100.0),
        _visit(30, 150.0, 250.0),
    ]
    embeddings = {
        10: _unit_vec([1.0, 0.0, 0.0]),
        20: _unit_vec([0.0, 1.0, 0.0]),
        30: _unit_vec([0.0, 0.0, 1.0]),
    }

    mapping = merge_customers(visits, embeddings)

    assert mapping[20] == "C-001"
    assert mapping[30] == "C-002"
    assert mapping[10] == "C-003"


def test_embedding_normalised() -> None:
    rng = np.random.default_rng(42)
    crops = [
        rng.integers(0, 256, size=(100, 50, 3), dtype=np.uint8),
        rng.integers(0, 256, size=(120, 60, 3), dtype=np.uint8),
    ]

    emb = appearance_embedding(crops)

    assert emb.shape == (16 * 8,)
    assert np.linalg.norm(emb) == pytest.approx(1.0)


def test_fragmented_track_rejoined() -> None:
    # Review Focus 1: three non-overlapping fragments with ~0.95 cosine similarity get one id.
    visits = [
        _visit(1, 0.0, 30.0),
        _visit(2, 35.0, 70.0),
        _visit(3, 75.0, 120.0),
    ]
    # Construct unit vectors where pairwise cosines are >= 0.95.
    theta = np.arccos(0.95)
    e1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    e2 = np.array([np.cos(theta), np.sin(theta), 0.0], dtype=np.float32)
    e3 = np.array([np.cos(theta), 0.0, np.sin(theta)], dtype=np.float32)
    assert float(np.dot(e1, e2)) == pytest.approx(0.95, abs=1e-5)
    assert float(np.dot(e1, e3)) == pytest.approx(0.95, abs=1e-5)

    mapping = merge_customers(visits, {1: e1, 2: e2, 3: e3}, threshold=0.85)

    assert mapping == {1: "C-001", 2: "C-001", 3: "C-001"}


def test_transitive_overlap_prevented() -> None:
    # Track 1 (0-100) and Track 2 (50-150) overlap, so they cannot share a customer ID
    # even though both are non-overlapping and highly similar to Track 3 (200-300).
    visits = [
        _visit(1, 0.0, 100.0),
        _visit(2, 50.0, 150.0),
        _visit(3, 200.0, 300.0),
    ]
    e3 = _unit_vec([1.0, 0.0, 0.0])
    e1 = _unit_vec([0.99, 0.14, 0.0])  # sim(1, 3) ~ 0.990
    e2 = _unit_vec([0.96, 0.0, 0.28])  # sim(2, 3) ~ 0.960

    mapping = merge_customers(visits, {1: e1, 2: e2, 3: e3}, threshold=0.85)

    assert mapping[1] == mapping[3]
    assert mapping[2] != mapping[1]
    assert mapping == {1: "C-001", 2: "C-002", 3: "C-001"}


def test_missing_embedding_gets_own_id() -> None:
    visits = [_visit(1, 0.0, 50.0), _visit(2, 100.0, 150.0)]
    embeddings = {1: _unit_vec([1.0, 0.0, 0.0])}

    mapping = merge_customers(visits, embeddings)

    assert mapping == {1: "C-001", 2: "C-002"}


def test_empty_visits_returns_empty_mapping() -> None:
    assert merge_customers([], {}) == {}


def test_appearance_embedding_uses_torso_and_caps_crops() -> None:
    # Two crops with identical torso (rows 20..60) but different head/legs should match closely.
    crop_a = np.zeros((100, 40, 3), dtype=np.uint8)
    crop_b = np.zeros((100, 40, 3), dtype=np.uint8)
    # Head (0..20) and legs (60..100) differ
    crop_a[:20, :] = (255, 0, 0)
    crop_a[60:, :] = (0, 255, 0)
    crop_b[:20, :] = (0, 0, 255)
    crop_b[60:, :] = (255, 255, 0)
    # Torso (20..60) identical
    crop_a[20:60, :] = (40, 120, 200)
    crop_b[20:60, :] = (40, 120, 200)

    emb_a = appearance_embedding([crop_a])
    emb_b = appearance_embedding([crop_b])
    assert float(np.dot(emb_a, emb_b)) == pytest.approx(1.0)

    # More than 10 crops is accepted and still produces a unit vector.
    emb_many = appearance_embedding([crop_a] * 15)
    assert emb_many.shape == (16 * 8,)
    assert np.linalg.norm(emb_many) == pytest.approx(1.0)

    # Empty crop list produces a zero vector without raising.
    emb_empty = appearance_embedding([])
    assert emb_empty.shape == (16 * 8,)
    assert np.linalg.norm(emb_empty) == 0.0
