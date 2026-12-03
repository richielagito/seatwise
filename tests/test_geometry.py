from seatwise.geometry import anchor, point_in_polygon, side_of_line


def test_anchor_is_bottom_centre() -> None:
    assert anchor((10, 20, 30, 60)) == (20, 60)


def test_point_in_polygon_square() -> None:
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    assert point_in_polygon((5.0, 5.0), square) is True
    assert point_in_polygon((15.0, 5.0), square) is False


def test_point_in_polygon_concave() -> None:
    # L-shaped polygon
    l_shape = [
        (0.0, 0.0),
        (10.0, 0.0),
        (10.0, 4.0),
        (4.0, 4.0),
        (4.0, 10.0),
        (0.0, 10.0),
    ]
    assert point_in_polygon((2.0, 2.0), l_shape) is True
    assert point_in_polygon((2.0, 8.0), l_shape) is True
    assert point_in_polygon((8.0, 8.0), l_shape) is False


def test_side_of_line_signs() -> None:
    a = (0.0, 0.0)
    b = (10.0, 0.0)
    pos = side_of_line((5.0, 5.0), a, b)
    neg = side_of_line((5.0, -5.0), a, b)
    on_line = side_of_line((5.0, 0.0), a, b)

    assert pos in (-1, 1)
    assert neg in (-1, 1)
    assert pos == -neg
    assert on_line == 0


def test_point_in_polygon_degenerate() -> None:
    assert point_in_polygon((0.0, 0.0), []) is False
    assert point_in_polygon((0.0, 0.0), [(0.0, 0.0), (10.0, 0.0)]) is False
    assert point_in_polygon((5.0, 0.0), [(0.0, 0.0), (5.0, 0.0), (10.0, 0.0)]) is False
