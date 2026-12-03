from pathlib import Path

import pytest

from seatwise.config import CameraConfig, ConfigError, Line, Table, load_config


def test_load_config_roundtrip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "zones.yaml"
    cfg_path.write_text(
        """
name: cafe-front
frame_size: [1280, 720]
entrance:
  a: [100, 50]
  b: [100, 400]
  inside: 1
tables:
  - id: t1
    label: Window 1
    seats: 2
    polygon: [[200, 200], [350, 200], [350, 350], [200, 350]]
  - id: t2
    label: Corner 2
    seats: 4
    polygon: [[500, 200], [700, 200], [700, 400], [500, 400]]
""".strip(),
        encoding="utf-8",
    )

    cfg = load_config(cfg_path, frame_size=(1280, 720))

    assert isinstance(cfg, CameraConfig)
    assert cfg.name == "cafe-front"
    assert cfg.frame_size == (1280, 720)
    assert isinstance(cfg.entrance, Line)
    assert cfg.entrance.inside in (1, -1)
    assert cfg.entrance.a == (100.0, 50.0)
    assert cfg.entrance.b == (100.0, 400.0)
    assert len(cfg.tables) == 2
    assert cfg.tables[0] == Table(
        id="t1",
        label="Window 1",
        seats=2,
        polygon=[(200.0, 200.0), (350.0, 200.0), (350.0, 350.0), (200.0, 350.0)],
    )


def test_load_config_frame_size_mismatch(tmp_path: Path) -> None:
    cfg_path = tmp_path / "zones.yaml"
    cfg_path.write_text(
        """
name: cafe-front
frame_size: [1280, 720]
entrance:
  a: [100, 50]
  b: [100, 400]
  inside: 1
tables: []
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as exc_info:
        load_config(cfg_path, frame_size=(1920, 1080))

    msg = str(exc_info.value)
    assert "1280x720" in msg
    assert "1920x1080" in msg


def test_load_config_zone_out_of_frame(tmp_path: Path) -> None:
    cfg_path = tmp_path / "zones.yaml"
    cfg_path.write_text(
        """
name: cafe-front
frame_size: [1280, 720]
entrance:
  a: [100, 50]
  b: [100, 400]
  inside: -1
tables:
  - id: t3
    label: Patio 3
    seats: 2
    polygon: [[100, 10], [2000, 10], [2000, 100], [100, 100]]
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as exc_info:
        load_config(cfg_path)

    assert "t3" in str(exc_info.value)


def test_load_config_entrance_out_of_frame(tmp_path: Path) -> None:
    cfg_path = tmp_path / "zones.yaml"
    cfg_path.write_text(
        """
name: cafe-front
frame_size: [1280, 720]
entrance:
  a: [-5, 50]
  b: [100, 400]
  inside: 1
tables: []
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as exc_info:
        load_config(cfg_path)

    assert "entrance" in str(exc_info.value)


def test_load_config_without_entrance(tmp_path: Path) -> None:
    cfg_path = tmp_path / "zones.yaml"
    cfg_path.write_text(
        """
name: cafe-interior
frame_size: [1280, 720]
entrance: null
tables:
  - id: t1
    label: Table 1
    seats: 2
    polygon: [[10, 10], [50, 10], [50, 50], [10, 50]]
""".strip(),
        encoding="utf-8",
    )

    cfg = load_config(cfg_path)
    assert cfg.entrance is None
    assert len(cfg.tables) == 1


def test_load_config_invalid_inside_sign(tmp_path: Path) -> None:
    cfg_path = tmp_path / "zones.yaml"
    cfg_path.write_text(
        """
name: cafe-front
frame_size: [1280, 720]
entrance:
  a: [100, 50]
  b: [100, 400]
  inside: 0
tables: []
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as exc_info:
        load_config(cfg_path)

    assert "entrance" in str(exc_info.value)


def test_load_config_malformed_yaml(tmp_path: Path) -> None:
    cfg_path = tmp_path / "zones.yaml"
    cfg_path.write_text("name: [unclosed", encoding="utf-8")

    with pytest.raises(ConfigError):
        load_config(cfg_path)


def test_load_config_degenerate_entrance(tmp_path: Path) -> None:
    cfg_path = tmp_path / "zones.yaml"
    cfg_path.write_text(
        """
name: cafe-front
frame_size: [1280, 720]
entrance:
  a: [100, 50]
  b: [100, 50]
  inside: 1
tables: []
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as exc_info:
        load_config(cfg_path)

    assert "entrance" in str(exc_info.value)


def test_load_config_empty_table_id(tmp_path: Path) -> None:
    cfg_path = tmp_path / "zones.yaml"
    cfg_path.write_text(
        """
name: cafe-front
frame_size: [1280, 720]
entrance: null
tables:
  - id: null
    label: Table 1
    seats: 2
    polygon: [[10, 10], [50, 10], [50, 50], [10, 50]]
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError):
        load_config(cfg_path)
