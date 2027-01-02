import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from shop.domain.imposition import (
    Constraints,
    CutLine,
    ImpositionRequest,
    ImpossibleLayout,
    Item,
    Margins,
    Placement,
    Sheet,
    UnsupportedRequest,
    impose,
)

REGRESSIONS: list[tuple[int, int, int, int, int]] = [
    (90, 200, 6, 6, 1),
    (90, 200, 10, 6, 2),
    (90, 200, 12, 6, 2),
    (90, 200, 13, 6, 3),
    (100, 150, 10, 9, 2),
    (100, 150, 18, 9, 2),
    (100, 150, 19, 9, 3),
]


def _request(
    width_mm: int,
    height_mm: int,
    quantity: int,
    margin_mm: int = 6,
    gap_mm: int = 3,
    bleed_mm: int = 0,
    rotation_allowed: bool = True,
    draw_crop_marks: bool = False,
    marks_space_mm: int = 0,
    design_id: int = 1,
) -> ImpositionRequest:
    return ImpositionRequest(
        sheet_width_mm=480,
        sheet_height_mm=330,
        items=[
            Item(
                design_id=design_id,
                width_mm=width_mm,
                height_mm=height_mm,
                quantity=quantity,
                bleed_mm=bleed_mm,
                rotation_allowed=rotation_allowed,
            )
        ],
        constraints=Constraints(
            margins_mm=Margins(
                top_mm=margin_mm,
                right_mm=margin_mm,
                bottom_mm=margin_mm,
                left_mm=margin_mm,
            ),
            gap_mm=gap_mm,
            draw_crop_marks=draw_crop_marks,
            marks_space_mm=marks_space_mm,
        ),
    )


def _generated_request(
    width_mm: int,
    height_mm: int,
    quantity: int,
    gap_mm: int,
    bleed_mm: int,
    rotation_allowed: bool,
    draw_crop_marks: bool,
    marks_space_mm: int,
    design_id: int,
) -> ImpositionRequest:
    return _request(
        width_mm,
        height_mm,
        quantity,
        margin_mm=6,
        gap_mm=gap_mm,
        bleed_mm=bleed_mm,
        rotation_allowed=rotation_allowed,
        draw_crop_marks=draw_crop_marks,
        marks_space_mm=marks_space_mm,
        design_id=design_id,
    )


VALID_REQUESTS = st.builds(
    _generated_request,
    width_mm=st.integers(min_value=20, max_value=200),
    height_mm=st.integers(min_value=20, max_value=200),
    quantity=st.integers(min_value=1, max_value=30),
    gap_mm=st.integers(min_value=2, max_value=8),
    bleed_mm=st.integers(min_value=0, max_value=3),
    rotation_allowed=st.booleans(),
    draw_crop_marks=st.booleans(),
    marks_space_mm=st.integers(min_value=0, max_value=4),
    design_id=st.integers(min_value=1, max_value=100),
)


def _placements(result_sheets: list[Sheet]) -> list[Placement]:
    return [placement for sheet in result_sheets for placement in sheet.placements]


def _axis_gap(first: Placement, second: Placement) -> tuple[float, float]:
    x_gap = max(
        first.x_mm - (second.x_mm + second.width_mm),
        second.x_mm - (first.x_mm + first.width_mm),
    )
    y_gap = max(
        first.y_mm - (second.y_mm + second.height_mm),
        second.y_mm - (first.y_mm + first.height_mm),
    )
    return x_gap, y_gap


@pytest.mark.parametrize(
    ("card_width_mm", "card_height_mm", "quantity", "expected_capacity", "expected_sheets"),
    REGRESSIONS,
)
def test_g10_regression_numbers(
    card_width_mm: int,
    card_height_mm: int,
    quantity: int,
    expected_capacity: int,
    expected_sheets: int,
) -> None:
    request = _request(card_width_mm, card_height_mm, quantity)
    result = impose(request)
    assert result.per_sheet_capacity[request.items[0].design_id] == expected_capacity
    assert result.sheet_count == expected_sheets


@pytest.mark.parametrize(
    ("card_width_mm", "card_height_mm", "quantity", "expected_capacity", "expected_sheets"),
    REGRESSIONS,
)
def test_gap_two_sheet_count_is_at_most_gap_three(
    card_width_mm: int,
    card_height_mm: int,
    quantity: int,
    expected_capacity: int,
    expected_sheets: int,
) -> None:
    del expected_capacity
    result = impose(_request(card_width_mm, card_height_mm, quantity, gap_mm=2))
    assert result.sheet_count <= expected_sheets


def test_orientation_choice_picks_fewer_sheets() -> None:
    request = _request(100, 150, 18)
    result = impose(request)
    assert result.per_sheet_capacity[request.items[0].design_id] == 9
    assert result.sheet_count == 2
    first = result.sheets[0].placements[0]
    assert first.rotated is True
    assert (first.width_mm, first.height_mm) == (150, 100)


def test_rotation_not_allowed_keeps_upright_orientation() -> None:
    request = _request(90, 200, 6, rotation_allowed=False)
    result = impose(request)
    assert result.per_sheet_capacity[request.items[0].design_id] == 5
    assert result.sheet_count == 2
    assert all(not placement.rotated for placement in _placements(result.sheets))


@given(VALID_REQUESTS)
@settings(max_examples=20, deadline=None)
def test_constraint_g4_1_every_card_inside_usable_area(request: ImpositionRequest) -> None:
    result = impose(request)
    margins = request.constraints.margins_mm
    for placement in _placements(result.sheets):
        assert placement.x_mm >= margins.left_mm
        assert placement.y_mm >= margins.top_mm
        assert placement.x_mm + placement.width_mm <= request.sheet_width_mm - margins.right_mm
        assert placement.y_mm + placement.height_mm <= request.sheet_height_mm - margins.bottom_mm


@given(VALID_REQUESTS)
@settings(max_examples=20, deadline=None)
def test_constraint_g4_2_gap_and_bleed_respected(request: ImpositionRequest) -> None:
    result = impose(request)
    item = request.items[0]
    required_gap_mm = max(request.constraints.gap_mm, 2 * item.bleed_mm)
    for sheet in result.sheets:
        for first_index, first in enumerate(sheet.placements):
            for second in sheet.placements[first_index + 1 :]:
                x_gap, y_gap = _axis_gap(first, second)
                assert x_gap >= required_gap_mm or y_gap >= required_gap_mm


@given(VALID_REQUESTS)
@settings(max_examples=20, deadline=None)
def test_constraint_g4_3_margin_at_least_bleed(request: ImpositionRequest) -> None:
    result = impose(request)
    item = request.items[0]
    margins = request.constraints.margins_mm
    assert margins.top_mm >= item.bleed_mm
    assert margins.right_mm >= item.bleed_mm
    assert margins.bottom_mm >= item.bleed_mm
    assert margins.left_mm >= item.bleed_mm
    for placement in _placements(result.sheets):
        assert placement.x_mm >= item.bleed_mm
        assert placement.y_mm >= item.bleed_mm
        assert placement.x_mm + placement.width_mm <= request.sheet_width_mm - item.bleed_mm
        assert placement.y_mm + placement.height_mm <= request.sheet_height_mm - item.bleed_mm


@given(VALID_REQUESTS)
@settings(max_examples=20, deadline=None)
def test_constraint_g4_4_rotation_only_when_allowed(request: ImpositionRequest) -> None:
    result = impose(request)
    item = request.items[0]
    for placement in _placements(result.sheets):
        if placement.rotated:
            assert item.rotation_allowed is True
            assert placement.width_mm == item.height_mm
            assert placement.height_mm == item.width_mm
        else:
            assert placement.width_mm == item.width_mm
            assert placement.height_mm == item.height_mm


@given(VALID_REQUESTS)
@settings(max_examples=20, deadline=None)
def test_constraint_g4_5_every_cut_is_full_length_and_straight(request: ImpositionRequest) -> None:
    result = impose(request)
    for sheet in result.sheets:
        for line in sheet.cut_lines:
            if line.orientation == "h":
                assert line.from_mm == 0
                assert line.to_mm == request.sheet_width_mm
            else:
                assert line.orientation == "v"
                assert line.from_mm == 0
                assert line.to_mm == request.sheet_height_mm


@given(VALID_REQUESTS)
@settings(max_examples=20, deadline=None)
def test_g8_every_card_edge_lies_on_full_sheet_cut_line(request: ImpositionRequest) -> None:
    result = impose(request)
    for sheet in result.sheets:
        vertical = {
            line.position_mm
            for line in sheet.cut_lines
            if line.orientation == "v"
            and line.from_mm == 0
            and line.to_mm == request.sheet_height_mm
        }
        horizontal = {
            line.position_mm
            for line in sheet.cut_lines
            if line.orientation == "h"
            and line.from_mm == 0
            and line.to_mm == request.sheet_width_mm
        }
        for placement in sheet.placements:
            assert placement.x_mm in vertical
            assert placement.x_mm + placement.width_mm in vertical
            assert placement.y_mm in horizontal
            assert placement.y_mm + placement.height_mm in horizontal


def test_g7_determinism_same_request_same_result() -> None:
    request = _request(90, 200, 13, gap_mm=2, bleed_mm=1)
    first = impose(request)
    second = impose(request)
    assert first.sheets == second.sheets
    assert first.sheet_count == second.sheet_count
    assert first.per_sheet_capacity == second.per_sheet_capacity
    assert first.utilization_percent == second.utilization_percent
    assert first.waste_mm2 == second.waste_mm2
    assert first.algorithm_version == second.algorithm_version
    assert first.warnings == second.warnings


@given(VALID_REQUESTS)
@settings(max_examples=30, deadline=None)
def test_property_every_card_placed(request: ImpositionRequest) -> None:
    result = impose(request)
    assert len(_placements(result.sheets)) == request.items[0].quantity


@given(VALID_REQUESTS)
@settings(max_examples=30, deadline=None)
def test_property_no_two_placements_overlap(request: ImpositionRequest) -> None:
    result = impose(request)
    for sheet in result.sheets:
        for first_index, first in enumerate(sheet.placements):
            for second in sheet.placements[first_index + 1 :]:
                x_gap, y_gap = _axis_gap(first, second)
                assert x_gap >= 0 or y_gap >= 0


@given(VALID_REQUESTS)
@settings(max_examples=30, deadline=None)
def test_property_placements_inside_usable_area(request: ImpositionRequest) -> None:
    result = impose(request)
    margins = request.constraints.margins_mm
    for placement in _placements(result.sheets):
        assert margins.left_mm <= placement.x_mm
        assert margins.top_mm <= placement.y_mm
        assert placement.x_mm + placement.width_mm <= request.sheet_width_mm - margins.right_mm
        assert placement.y_mm + placement.height_mm <= request.sheet_height_mm - margins.bottom_mm


@given(VALID_REQUESTS)
@settings(max_examples=30, deadline=None)
def test_property_gap_respected(request: ImpositionRequest) -> None:
    result = impose(request)
    item = request.items[0]
    required_gap_mm = max(request.constraints.gap_mm, 2 * item.bleed_mm)
    for sheet in result.sheets:
        for first_index, first in enumerate(sheet.placements):
            for second in sheet.placements[first_index + 1 :]:
                x_gap, y_gap = _axis_gap(first, second)
                assert max(x_gap, y_gap) >= required_gap_mm


@given(VALID_REQUESTS)
@settings(max_examples=30, deadline=None)
def test_property_cuttable(request: ImpositionRequest) -> None:
    result = impose(request)
    for sheet in result.sheets:
        vertical = {line.position_mm for line in sheet.cut_lines if line.orientation == "v"}
        horizontal = {line.position_mm for line in sheet.cut_lines if line.orientation == "h"}
        for placement in sheet.placements:
            assert placement.x_mm in vertical
            assert placement.x_mm + placement.width_mm in vertical
            assert placement.y_mm in horizontal
            assert placement.y_mm + placement.height_mm in horizontal


@given(VALID_REQUESTS)
@settings(max_examples=30, deadline=None)
def test_property_deterministic(request: ImpositionRequest) -> None:
    first = impose(request)
    second = impose(request)
    assert first == second


def test_card_larger_than_usable_area_raises() -> None:
    with pytest.raises(ImpossibleLayout):
        impose(_request(400, 400, 1))


def test_margin_larger_than_sheet_raises() -> None:
    request = ImpositionRequest(
        sheet_width_mm=100,
        sheet_height_mm=100,
        items=[Item(design_id=1, width_mm=10, height_mm=10, quantity=1)],
        constraints=Constraints(margins_mm=Margins(60, 60, 60, 60)),
    )
    with pytest.raises(ImpossibleLayout):
        impose(request)


def test_gap_below_two_raises() -> None:
    with pytest.raises(ImpossibleLayout):
        impose(_request(90, 200, 6, gap_mm=1))


def test_gap_that_leaves_no_room_raises() -> None:
    with pytest.raises(ImpossibleLayout):
        impose(_request(479, 329, 1, margin_mm=6, gap_mm=2))


def test_more_than_one_item_raises_unsupported_request() -> None:
    request = ImpositionRequest(
        sheet_width_mm=480,
        sheet_height_mm=330,
        items=[
            Item(design_id=1, width_mm=90, height_mm=200, quantity=1),
            Item(design_id=2, width_mm=90, height_mm=200, quantity=1),
        ],
        constraints=Constraints(margins_mm=Margins(6, 6, 6, 6)),
    )
    with pytest.raises(UnsupportedRequest, match=r"G-5\.4"):
        impose(request)


def test_cutline_type_is_used() -> None:
    request = _request(90, 200, 6)
    result = impose(request)
    assert all(isinstance(line, CutLine) for sheet in result.sheets for line in sheet.cut_lines)


# --- grid-v2 tests -----------------------------------------------------------

def _grid_v2_request(
    width_mm: int,
    height_mm: int,
    quantities: list[int],
    margin_mm: int = 6,
    gap_mm: int = 3,
    design_ids: list[int] | None = None,
) -> ImpositionRequest:
    if design_ids is None:
        design_ids = list(range(1, len(quantities) + 1))
    return ImpositionRequest(
        sheet_width_mm=480,
        sheet_height_mm=330,
        items=[
            Item(
                design_id=design_ids[i],
                width_mm=width_mm,
                height_mm=height_mm,
                quantity=quantities[i],
            )
            for i in range(len(quantities))
        ],
        constraints=Constraints(
            margins_mm=Margins(
                top_mm=margin_mm,
                right_mm=margin_mm,
                bottom_mm=margin_mm,
                left_mm=margin_mm,
            ),
            gap_mm=gap_mm,
        ),
        algorithm_version="grid-v2",
    )


def test_grid_v2_same_capacity_as_grid_v1() -> None:
    """grid-v2 gives the same per-sheet capacity as grid-v1 for the same size."""
    v1 = impose(_request(90, 200, 13))
    v2 = impose(_grid_v2_request(90, 200, [13]))
    assert v1.per_sheet_capacity == v2.per_sheet_capacity


def test_grid_v2_remainder_sheet_only_when_not_divisible() -> None:
    """A remainder sheet appears only when the count does not divide evenly."""
    # 12 cards, capacity 6 per sheet → 2 sheets, no remainder
    result = impose(_grid_v2_request(90, 200, [12]))
    assert result.sheet_count == 2
    assert all(len(sheet.placements) == 6 for sheet in result.sheets)

    # 13 cards, capacity 6 per sheet → 3 sheets, last sheet has 1
    result = impose(_grid_v2_request(90, 200, [13]))
    assert result.sheet_count == 3
    assert len(result.sheets[0].placements) == 6
    assert len(result.sheets[1].placements) == 6
    assert len(result.sheets[2].placements) == 1


def test_grid_v2_multiple_items_filled_in_order() -> None:
    """Items are placed in order, filling one sheet before the next."""
    result = impose(_grid_v2_request(90, 200, [5, 5], design_ids=[1, 2]))
    # Capacity is 6 per sheet (rotated orientation). 10 items → 2 sheets.
    assert result.sheet_count == 2
    # Items are placed in order across sheets: sheet 0 gets 5 of design 1 + 1 of design 2
    sheet0 = result.sheets[0]
    assert len(sheet0.placements) == 6
    assert [p.design_id for p in sheet0.placements[:5]] == [1, 1, 1, 1, 1]
    assert sheet0.placements[5].design_id == 2
    # Sheet 1 gets the remaining 4 of design 2
    sheet1 = result.sheets[1]
    assert len(sheet1.placements) == 4
    assert all(p.design_id == 2 for p in sheet1.placements)


def test_grid_v2_different_sizes_rejected() -> None:
    """Items with different widths/heights are rejected with a clear error."""
    request = ImpositionRequest(
        sheet_width_mm=480,
        sheet_height_mm=330,
        items=[
            Item(design_id=1, width_mm=90, height_mm=200, quantity=1),
            Item(design_id=2, width_mm=100, height_mm=200, quantity=1),
        ],
        constraints=Constraints(margins_mm=Margins(6, 6, 6, 6)),
        algorithm_version="grid-v2",
    )
    with pytest.raises(ImpossibleLayout, match=r"same width and height"):
        impose(request)


def test_grid_v2_card_larger_than_usable_area_raises() -> None:
    with pytest.raises(ImpossibleLayout):
        impose(_grid_v2_request(400, 400, [1]))


def test_grid_v2_rotated_placement_dimensions() -> None:
    """A rotated placement has swapped width/height and fits inside the card rect."""
    # 70x110 card at margin 4/gap 2 on 480x330 sheet
    # usable: 472x322
    # upright: (472+2)//(70+2)=6 cols, (322+2)//(110+2)=2 rows, cap=12
    # rotated: (472+2)//(110+2)=4 cols, (322+2)//(70+2)=4 rows, cap=16
    # rotated wins → rotated orientation
    result = impose(_grid_v2_request(70, 110, [1]))
    assert result.sheet_count == 1
    placement = result.sheets[0].placements[0]
    assert placement.rotated is True
    # Rotated: width_mm and height_mm are swapped (110x70)
    assert placement.width_mm == 110
    assert placement.height_mm == 70
    # Placement stays inside usable area (margin 4)
    assert placement.x_mm >= 4
    assert placement.y_mm >= 4
    assert placement.x_mm + placement.width_mm <= 480 - 4
    assert placement.y_mm + placement.height_mm <= 330 - 4
