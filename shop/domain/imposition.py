"""Imposition engine for contract grid-v1.

Pure domain code: standard library only, no I/O, no clock, no randomness.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Margins:
    """Sheet margins in millimetres; the operator may set them to a tenth of a mm."""

    top_mm: float
    right_mm: float
    bottom_mm: float
    left_mm: float


@dataclass(frozen=True)
class Item:
    design_id: int
    width_mm: int
    height_mm: int
    quantity: int
    bleed_mm: int = 0
    rotation_allowed: bool = True


@dataclass(frozen=True)
class Constraints:
    margins_mm: Margins
    gap_mm: float = 3
    draw_crop_marks: bool = False
    marks_space_mm: float = 0


@dataclass(frozen=True)
class ImpositionRequest:
    sheet_width_mm: int
    sheet_height_mm: int
    items: list[Item]
    constraints: Constraints
    algorithm_version: str = "grid-v1"


@dataclass(frozen=True)
class Placement:
    design_id: int
    sheet_index: int
    x_mm: float
    y_mm: float
    width_mm: float
    height_mm: float
    rotated: bool


@dataclass(frozen=True)
class CutLine:
    orientation: str
    position_mm: float
    from_mm: float
    to_mm: float


@dataclass(frozen=True)
class Sheet:
    index: int
    placements: list[Placement]
    cut_lines: list[CutLine]


@dataclass(frozen=True)
class ImpositionResult:
    sheets: list[Sheet]
    sheet_count: int
    per_sheet_capacity: dict[int, int]
    utilization_percent: float
    waste_mm2: float
    algorithm_version: str
    warnings: list[str]


class ImpossibleLayout(Exception):
    """The request cannot produce a cuttable layout satisfying the contract."""


class UnsupportedRequest(Exception):
    """The request asks for a rule not implemented in grid-v1."""


@dataclass(frozen=True)
class _Orientation:
    width_mm: float
    height_mm: float
    rotated: bool
    columns: int
    rows: int

    @property
    def capacity(self) -> int:
        return self.columns * self.rows


def _ceil_divide(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    return -(-numerator // denominator)


_TENTHS = 10
# Float arithmetic must not cost a card, so capacities are counted in whole tenths.
_EPSILON_MM = 1e-6


def _axis_capacity(usable_mm: float, size_mm: float, gap_mm: float) -> int:
    usable = round(usable_mm * _TENTHS)
    size = round(size_mm * _TENTHS)
    gap = round(gap_mm * _TENTHS)
    if size <= 0:
        return 0
    return (usable + gap) // (size + gap)


def _evaluate_orientation(
    usable_width_mm: float,
    usable_height_mm: float,
    width_mm: float,
    height_mm: float,
    gap_mm: float,
    rotated: bool,
) -> _Orientation:
    columns = _axis_capacity(usable_width_mm, width_mm, gap_mm)
    rows = _axis_capacity(usable_height_mm, height_mm, gap_mm)
    return _Orientation(
        width_mm=width_mm,
        height_mm=height_mm,
        rotated=rotated,
        columns=columns,
        rows=rows,
    )


def _validate_request(request: ImpositionRequest) -> tuple[Item, Margins, float, float]:
    if request.algorithm_version != "grid-v1":
        raise UnsupportedRequest(f"algorithm_version {request.algorithm_version!r} is unsupported")
    if len(request.items) != 1:
        raise UnsupportedRequest(
            "G-5.4 shelf layout is not implemented; exactly one item is supported"
        )

    item = request.items[0]
    constraints = request.constraints
    margins = constraints.margins_mm

    if request.sheet_width_mm <= 0 or request.sheet_height_mm <= 0:
        raise ImpossibleLayout("sheet dimensions must be positive")
    if item.width_mm <= 0 or item.height_mm <= 0 or item.quantity <= 0:
        raise ImpossibleLayout("card dimensions and quantity must be positive")
    if item.bleed_mm < 0:
        raise ImpossibleLayout("bleed must not be negative")
    if constraints.gap_mm < 2:
        raise ImpossibleLayout("G-9: gap_mm below 2 is invalid")
    if constraints.draw_crop_marks and constraints.marks_space_mm < 0:
        raise ImpossibleLayout("marks space must not be negative")
    if min(margins.top_mm, margins.right_mm, margins.bottom_mm, margins.left_mm) < 0:
        raise ImpossibleLayout("margins must not be negative")
    if min(margins.top_mm, margins.right_mm, margins.bottom_mm, margins.left_mm) < item.bleed_mm:
        raise ImpossibleLayout("G-4.3: margin must be at least the bleed")

    usable_width_mm = request.sheet_width_mm - margins.left_mm - margins.right_mm
    usable_height_mm = request.sheet_height_mm - margins.top_mm - margins.bottom_mm
    if usable_width_mm <= 0 or usable_height_mm <= 0:
        raise ImpossibleLayout("margins leave no usable area")
    return item, margins, usable_width_mm, usable_height_mm


def _required_gap_mm(item: Item, constraints: Constraints) -> float:
    gap_mm = max(constraints.gap_mm, 2 * item.bleed_mm)
    if constraints.draw_crop_marks:
        gap_mm += constraints.marks_space_mm
    return gap_mm


def _choose_orientation(
    item: Item,
    usable_width_mm: float,
    usable_height_mm: float,
    gap_mm: float,
) -> _Orientation:
    upright = _evaluate_orientation(
        usable_width_mm,
        usable_height_mm,
        item.width_mm,
        item.height_mm,
        gap_mm,
        rotated=False,
    )
    candidates = [upright]
    if item.rotation_allowed and item.width_mm != item.height_mm:
        rotated = _evaluate_orientation(
            usable_width_mm,
            usable_height_mm,
            item.height_mm,
            item.width_mm,
            gap_mm,
            rotated=True,
        )
        candidates.append(rotated)

    viable = [orientation for orientation in candidates if orientation.capacity > 0]
    if not viable:
        raise ImpossibleLayout("G-6: card does not fit inside the usable area")
    if len(viable) == 1:
        return viable[0]

    rotated_orientation = viable[1]
    upright_sheets = _ceil_divide(item.quantity, upright.capacity)
    rotated_sheets = _ceil_divide(item.quantity, rotated_orientation.capacity)
    if upright_sheets < rotated_sheets:
        return upright
    if rotated_sheets < upright_sheets:
        return rotated_orientation
    # G-10 fixes the larger-capacity orientation on a sheet-count tie; capacity ties go upright.
    if rotated_orientation.capacity > upright.capacity:
        return rotated_orientation
    return upright


def _build_cut_lines(
    placements: list[Placement],
    sheet_width_mm: int,
    sheet_height_mm: int,
) -> list[CutLine]:
    x_edges = sorted(
        {placement.x_mm for placement in placements}
        | {placement.x_mm + placement.width_mm for placement in placements}
    )
    y_edges = sorted(
        {placement.y_mm for placement in placements}
        | {placement.y_mm + placement.height_mm for placement in placements}
    )
    horizontal = [
        CutLine(orientation="h", position_mm=y_mm, from_mm=0, to_mm=sheet_width_mm)
        for y_mm in y_edges
    ]
    vertical = [
        CutLine(orientation="v", position_mm=x_mm, from_mm=0, to_mm=sheet_height_mm)
        for x_mm in x_edges
    ]
    return horizontal + vertical


def _build_sheet(
    sheet_index: int,
    card_count: int,
    item: Item,
    orientation: _Orientation,
    margins: Margins,
    gap_mm: float,
    sheet_width_mm: int,
    sheet_height_mm: int,
) -> Sheet:
    placements: list[Placement] = []
    for card_index in range(card_count):
        row = card_index // orientation.columns
        column = card_index % orientation.columns
        x_mm = margins.left_mm + column * (orientation.width_mm + gap_mm)
        y_mm = margins.top_mm + row * (orientation.height_mm + gap_mm)
        placements.append(
            Placement(
                design_id=item.design_id,
                sheet_index=sheet_index,
                x_mm=x_mm,
                y_mm=y_mm,
                width_mm=orientation.width_mm,
                height_mm=orientation.height_mm,
                rotated=orientation.rotated,
            )
        )
    return Sheet(
        index=sheet_index,
        placements=placements,
        cut_lines=_build_cut_lines(placements, sheet_width_mm, sheet_height_mm),
    )


def _separated_enough(first: Placement, second: Placement, required_gap_mm: float) -> bool:
    x_gap = max(
        first.x_mm - (second.x_mm + second.width_mm),
        second.x_mm - (first.x_mm + first.width_mm),
    )
    y_gap = max(
        first.y_mm - (second.y_mm + second.height_mm),
        second.y_mm - (first.y_mm + first.height_mm),
    )
    return x_gap >= required_gap_mm or y_gap >= required_gap_mm


def _verify_sheet(
    sheet: Sheet,
    request: ImpositionRequest,
    item: Item,
    margins: Margins,
    required_gap_mm: float,
    orientation: _Orientation,
) -> int:
    if sheet.index < 0:
        raise ImpossibleLayout("sheet index is invalid")
    if not sheet.placements:
        raise ImpossibleLayout("sheet has no placements")

    vertical_lines = {
        line.position_mm
        for line in sheet.cut_lines
        if line.orientation == "v" and line.from_mm == 0 and line.to_mm == request.sheet_height_mm
    }
    horizontal_lines = {
        line.position_mm
        for line in sheet.cut_lines
        if line.orientation == "h" and line.from_mm == 0 and line.to_mm == request.sheet_width_mm
    }
    for line in sheet.cut_lines:
        if line.orientation == "h":
            valid = line.from_mm == 0 and line.to_mm == request.sheet_width_mm
        elif line.orientation == "v":
            valid = line.from_mm == 0 and line.to_mm == request.sheet_height_mm
        else:
            valid = False
        if not valid:
            raise ImpossibleLayout("G-4.5: cut line does not span the sheet")

    for placement in sheet.placements:
        if placement.design_id != item.design_id or placement.sheet_index != sheet.index:
            raise ImpossibleLayout("placement identifiers do not match the sheet")
        if placement.rotated and not item.rotation_allowed:
            raise ImpossibleLayout("G-4.4: rotation is not allowed for this card")
        if (
            placement.width_mm != orientation.width_mm
            or placement.height_mm != orientation.height_mm
        ):
            raise ImpossibleLayout("placement dimensions do not match the chosen orientation")
        if (
            placement.x_mm < margins.left_mm - _EPSILON_MM
            or placement.y_mm < margins.top_mm - _EPSILON_MM
            or placement.x_mm + placement.width_mm
            > request.sheet_width_mm - margins.right_mm + _EPSILON_MM
            or placement.y_mm + placement.height_mm
            > request.sheet_height_mm - margins.bottom_mm + _EPSILON_MM
        ):
            raise ImpossibleLayout("G-4.1: card is outside the usable area")
        if (
            placement.x_mm not in vertical_lines
            or placement.x_mm + placement.width_mm not in vertical_lines
            or placement.y_mm not in horizontal_lines
            or placement.y_mm + placement.height_mm not in horizontal_lines
        ):
            raise ImpossibleLayout("G-8: card edge does not lie on a full-sheet cut line")

    for first_index, first in enumerate(sheet.placements):
        for second in sheet.placements[first_index + 1 :]:
            if not _separated_enough(first, second, required_gap_mm):
                raise ImpossibleLayout("G-4.2: cards overlap or violate the gap")
    return len(sheet.placements)


def _verify_result(
    request: ImpositionRequest,
    item: Item,
    margins: Margins,
    required_gap_mm: float,
    orientation: _Orientation,
    result: ImpositionResult,
) -> None:
    if result.sheet_count != len(result.sheets):
        raise ImpossibleLayout("sheet_count does not match sheets")
    if min(margins.top_mm, margins.right_mm, margins.bottom_mm, margins.left_mm) < item.bleed_mm:
        raise ImpossibleLayout("G-4.3: margin is smaller than bleed")
    placed_count = 0
    for expected_index, sheet in enumerate(result.sheets):
        if sheet.index != expected_index:
            raise ImpossibleLayout("sheet indices are not sequential")
        placed_count += _verify_sheet(sheet, request, item, margins, required_gap_mm, orientation)
    if placed_count != item.quantity:
        raise ImpossibleLayout("G-5.6: not every card was placed")


def impose(request: ImpositionRequest) -> ImpositionResult:
    if request.algorithm_version == "grid-v2":
        return _impose_grid_v2(request)
    item, margins, usable_width_mm, usable_height_mm = _validate_request(request)
    constraints = request.constraints
    required_gap_mm = _required_gap_mm(item, constraints)
    orientation = _choose_orientation(item, usable_width_mm, usable_height_mm, required_gap_mm)
    capacity = orientation.capacity
    sheet_count = _ceil_divide(item.quantity, capacity)

    sheets: list[Sheet] = []
    remaining = item.quantity
    for sheet_index in range(sheet_count):
        card_count = min(capacity, remaining)
        sheets.append(
            _build_sheet(
                sheet_index,
                card_count,
                item,
                orientation,
                margins,
                required_gap_mm,
                request.sheet_width_mm,
                request.sheet_height_mm,
            )
        )
        remaining -= card_count

    placed_area_mm2 = sum(
        placement.width_mm * placement.height_mm
        for sheet in sheets
        for placement in sheet.placements
    )
    total_area_mm2 = sheet_count * request.sheet_width_mm * request.sheet_height_mm
    waste_mm2 = total_area_mm2 - placed_area_mm2
    utilization_percent = placed_area_mm2 * 100 / total_area_mm2

    result = ImpositionResult(
        sheets=sheets,
        sheet_count=sheet_count,
        per_sheet_capacity={item.design_id: capacity},
        utilization_percent=utilization_percent,
        waste_mm2=waste_mm2,
        algorithm_version=request.algorithm_version,
        warnings=[],
    )
    _verify_result(request, item, margins, required_gap_mm, orientation, result)
    return result


def _impose_grid_v2(request: ImpositionRequest) -> ImpositionResult:
    """grid-v2: many items sharing one size, placed in order, one sheet at a time.

    Keeps every grid-v1 rule: same sheet size, margins, gap, capacity per sheet,
    and cut lines. All items must share the same width and height.
    """
    if not request.items:
        raise ImpossibleLayout("grid-v2 requires at least one item")

    for item in request.items:
        if item.quantity <= 0:
            raise ImpossibleLayout(f"G-5.1: item {item.design_id} quantity must be positive")

    first_item = request.items[0]
    for item in request.items[1:]:
        if item.width_mm != first_item.width_mm or item.height_mm != first_item.height_mm:
            raise ImpossibleLayout(
                "G-5.4: grid-v2 requires all items to share the same width and height"
            )

    constraints = request.constraints
    margins = constraints.margins_mm

    if request.sheet_width_mm <= 0 or request.sheet_height_mm <= 0:
        raise ImpossibleLayout("sheet dimensions must be positive")
    if first_item.width_mm <= 0 or first_item.height_mm <= 0:
        raise ImpossibleLayout("card dimensions must be positive")
    if first_item.bleed_mm < 0:
        raise ImpossibleLayout("bleed must not be negative")
    if constraints.gap_mm < 2:
        raise ImpossibleLayout("G-9: gap_mm below 2 is invalid")
    if constraints.draw_crop_marks and constraints.marks_space_mm < 0:
        raise ImpossibleLayout("marks space must not be negative")
    if min(margins.top_mm, margins.right_mm, margins.bottom_mm, margins.left_mm) < 0:
        raise ImpossibleLayout("margins must not be negative")
    if (
        min(margins.top_mm, margins.right_mm, margins.bottom_mm, margins.left_mm)
        < first_item.bleed_mm
    ):
        raise ImpossibleLayout("G-4.3: margin must be at least the bleed")

    usable_width_mm = request.sheet_width_mm - margins.left_mm - margins.right_mm
    usable_height_mm = request.sheet_height_mm - margins.top_mm - margins.bottom_mm
    if usable_width_mm <= 0 or usable_height_mm <= 0:
        raise ImpossibleLayout("margins leave no usable area")

    required_gap_mm = max(constraints.gap_mm, 2 * first_item.bleed_mm)
    if constraints.draw_crop_marks:
        required_gap_mm += constraints.marks_space_mm

    orientation = _choose_orientation(
        first_item, usable_width_mm, usable_height_mm, required_gap_mm
    )
    capacity = orientation.capacity
    gap_mm = required_gap_mm

    total_items = sum(item.quantity for item in request.items)
    sheet_count = _ceil_divide(total_items, capacity)

    sheets: list[Sheet] = []
    remaining = total_items
    item_index = 0
    current_item = request.items[item_index]
    current_remaining = current_item.quantity
    design_id = current_item.design_id

    for sheet_index in range(sheet_count):
        card_count = min(capacity, remaining)
        placements: list[Placement] = []
        for placement_index in range(card_count):
            column = placement_index % orientation.columns
            row = placement_index // orientation.columns
            x_mm = margins.left_mm + column * (orientation.width_mm + gap_mm)
            y_mm = margins.top_mm + row * (orientation.height_mm + gap_mm)
            placements.append(
                Placement(
                    design_id=design_id,
                    sheet_index=sheet_index,
                    x_mm=x_mm,
                    y_mm=y_mm,
                    width_mm=orientation.width_mm,
                    height_mm=orientation.height_mm,
                    rotated=orientation.rotated,
                )
            )
            current_remaining -= 1
            if current_remaining == 0 and item_index < len(request.items) - 1:
                item_index += 1
                current_item = request.items[item_index]
                current_remaining = current_item.quantity
                design_id = current_item.design_id

        sheets.append(
            Sheet(
                index=sheet_index,
                placements=placements,
                cut_lines=_build_cut_lines(
                    placements, request.sheet_width_mm, request.sheet_height_mm
                ),
            )
        )
        remaining -= card_count

    placed_area_mm2 = sum(
        placement.width_mm * placement.height_mm
        for sheet in sheets
        for placement in sheet.placements
    )
    total_area_mm2 = sheet_count * request.sheet_width_mm * request.sheet_height_mm
    waste_mm2 = total_area_mm2 - placed_area_mm2
    utilization_percent = placed_area_mm2 * 100 / total_area_mm2

    per_sheet_capacity = {item.design_id: capacity for item in request.items}

    result = ImpositionResult(
        sheets=sheets,
        sheet_count=sheet_count,
        per_sheet_capacity=per_sheet_capacity,
        utilization_percent=utilization_percent,
        waste_mm2=waste_mm2,
        algorithm_version="grid-v2",
        warnings=[],
    )
    _verify_grid_v2_result(
        request, first_item, margins, required_gap_mm, orientation, result
    )
    return result


def _verify_grid_v2_result(
    request: ImpositionRequest,
    item: Item,
    margins: Margins,
    required_gap_mm: float,
    orientation: _Orientation,
    result: ImpositionResult,
) -> None:
    if result.sheet_count != len(result.sheets):
        raise ImpossibleLayout("sheet_count does not match sheets")
    if min(margins.top_mm, margins.right_mm, margins.bottom_mm, margins.left_mm) < item.bleed_mm:
        raise ImpossibleLayout("G-4.3: margin is smaller than bleed")
    placed_count = 0
    valid_design_ids = {i.design_id for i in request.items}
    for expected_index, sheet in enumerate(result.sheets):
        if sheet.index != expected_index:
            raise ImpossibleLayout("sheet indices are not sequential")
        placed_count += _verify_sheet_multi_design(
            sheet, request, margins, required_gap_mm, orientation, valid_design_ids
        )
    if placed_count != sum(i.quantity for i in request.items):
        raise ImpossibleLayout("G-5.6: not every item was placed")


def _verify_sheet_multi_design(
    sheet: Sheet,
    request: ImpositionRequest,
    margins: Margins,
    required_gap_mm: float,
    orientation: _Orientation,
    valid_design_ids: set[int],
) -> int:
    if sheet.index < 0:
        raise ImpossibleLayout("sheet index is invalid")
    if not sheet.placements:
        raise ImpossibleLayout("sheet has no placements")

    vertical_lines = {
        line.position_mm
        for line in sheet.cut_lines
        if line.orientation == "v" and line.from_mm == 0 and line.to_mm == request.sheet_height_mm
    }
    horizontal_lines = {
        line.position_mm
        for line in sheet.cut_lines
        if line.orientation == "h" and line.from_mm == 0 and line.to_mm == request.sheet_width_mm
    }
    for line in sheet.cut_lines:
        if line.orientation == "h":
            valid = line.from_mm == 0 and line.to_mm == request.sheet_width_mm
        elif line.orientation == "v":
            valid = line.from_mm == 0 and line.to_mm == request.sheet_height_mm
        else:
            valid = False
        if not valid:
            raise ImpossibleLayout("G-4.5: cut line does not span the sheet")

    for placement in sheet.placements:
        if placement.sheet_index != sheet.index:
            raise ImpossibleLayout("placement identifiers do not match the sheet")
        if placement.design_id not in valid_design_ids:
            raise ImpossibleLayout("placement design_id is not one of the request items")
        if placement.rotated and not orientation.rotated:
            raise ImpossibleLayout("G-4.4: rotation is not allowed for this card")
        if (
            placement.width_mm != orientation.width_mm
            or placement.height_mm != orientation.height_mm
        ):
            raise ImpossibleLayout("placement dimensions do not match the chosen orientation")
        if (
            placement.x_mm < margins.left_mm - _EPSILON_MM
            or placement.y_mm < margins.top_mm - _EPSILON_MM
            or placement.x_mm + placement.width_mm
            > request.sheet_width_mm - margins.right_mm + _EPSILON_MM
            or placement.y_mm + placement.height_mm
            > request.sheet_height_mm - margins.bottom_mm + _EPSILON_MM
        ):
            raise ImpossibleLayout("G-4.1: card is outside the usable area")
        if (
            placement.x_mm not in vertical_lines
            or placement.x_mm + placement.width_mm not in vertical_lines
            or placement.y_mm not in horizontal_lines
            or placement.y_mm + placement.height_mm not in horizontal_lines
        ):
            raise ImpossibleLayout("G-8: card edge does not lie on a full-sheet cut line")

    for first_index, first in enumerate(sheet.placements):
        for second in sheet.placements[first_index + 1 :]:
            if not _separated_enough(first, second, required_gap_mm):
                raise ImpossibleLayout("G-4.2: cards overlap or violate the gap")
    return len(sheet.placements)
