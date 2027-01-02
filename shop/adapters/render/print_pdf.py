"""Print-ready PDF renderer for an ImpositionResult (G-11, G-7, I-2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import fitz

from shop.adapters.db.models import Design
from shop.adapters.render.arabic import insert_rtl_html
from shop.adapters.render.cover import CoverSource
from shop.domain.imposition import CutLine, ImpositionResult, Placement, Sheet

# PyMuPDF objects are untyped at this adapter boundary; Any is confined to this module.
_MM_PER_INCH = 25.4
_POINTS_PER_INCH = 72
_FIXED_PDF_DATE = "D:20000101000000Z"
_CALIBRATION_LENGTH_MM = 100
_CALIBRATION_LABEL = "معيار 100 مم"


def _mm_to_pt(length_mm: float) -> float:
    return length_mm * _POINTS_PER_INCH / _MM_PER_INCH


def _draw_calibration_bar(page: Any) -> None:
    y_mm = 3
    start_x_mm = 12
    end_x_mm = start_x_mm + _CALIBRATION_LENGTH_MM
    y_pt = _mm_to_pt(y_mm)
    start_x_pt = _mm_to_pt(start_x_mm)
    end_x_pt = _mm_to_pt(end_x_mm)
    page.draw_line(
        fitz.Point(start_x_pt, y_pt),
        fitz.Point(end_x_pt, y_pt),
        color=(0, 0, 0),
        width=0.7,
    )
    for tick_x_pt in (start_x_pt, end_x_pt):
        page.draw_line(
            fitz.Point(tick_x_pt, _mm_to_pt(1.5)),
            fitz.Point(tick_x_pt, _mm_to_pt(4.5)),
            color=(0, 0, 0),
            width=0.7,
        )
    label_rect = fitz.Rect(
        _mm_to_pt(end_x_mm + 4),
        _mm_to_pt(0.2),
        _mm_to_pt(end_x_mm + 88),
        _mm_to_pt(5.8),
    )
    insert_rtl_html(
        page,
        label_rect,
        f"<html dir='rtl' lang='ar'><body><p>{_CALIBRATION_LABEL}</p></body></html>",
        font_size_pt=5,
        extra_css="p { margin: 0; }",
    )


def _design_file_for(
    design_id: int,
    design_paths: dict[int, str] | None = None,
) -> str:
    if design_paths is not None and design_id in design_paths:
        return design_paths[design_id]
    design = Design.objects.filter(pk=design_id).first()
    if design is None:
        raise FileNotFoundError(f"design {design_id} not found")
    return str(design.file)


def _draw_placement(
    page: Any,
    placement: Placement,
    source: CoverSource,
) -> None:
    """Fill the placement box with the design: cover fit, overflow cropped, no stretch."""
    rect = fitz.Rect(
        _mm_to_pt(placement.x_mm),
        _mm_to_pt(placement.y_mm),
        _mm_to_pt(placement.x_mm + placement.width_mm),
        _mm_to_pt(placement.y_mm + placement.height_mm),
    )
    source.draw(page, rect, rotated=placement.rotated)


def render_print_file(
    result: ImpositionResult,
    out_path: str | Path,
    sheet_width_mm: int,
    sheet_height_mm: int,
    design_paths: dict[int, str] | None = None,
    collapse_sheets: bool = False,
) -> Path:
    """Render one page per sheet at the explicit sheet size, byte-identically for the same run.

    Every design fills its box exactly: the artwork covers the whole width and
    height it was laid out at, and whatever overflows is cropped.

    When ``collapse_sheets`` is true (card orders and single-image service),
    the output is at most two pages: one full sheet, plus one remainder page
    only when the quantity does not divide evenly. The caller reprints the
    full sheet page as many times as needed.
    """
    if sheet_width_mm <= 0 or sheet_height_mm <= 0:
        raise ValueError("sheet dimensions must be positive")
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    width_mm, height_mm = sheet_width_mm, sheet_height_mm

    sheets = result.sheets
    if collapse_sheets and sheets:
        capacity = result.per_sheet_capacity.get(
            sheets[0].placements[0].design_id, len(sheets[0].placements)
        )
        last = sheets[-1]
        if len(sheets) == 1 or len(last.placements) == capacity:
            # Single sheet, or divides evenly: one full sheet page only.
            sheets = [sheets[0]]
        else:
            # Full sheet page + remainder page.
            sheets = [sheets[0], last]

    sources: dict[int, CoverSource] = {}
    doc = fitz.open()
    try:
        for page_index, sheet in enumerate(sheets):
            page = doc.new_page(width=_mm_to_pt(width_mm), height=_mm_to_pt(height_mm))
            if page_index == 0:
                _draw_calibration_bar(page)
            for placement in sheet.placements:
                source = sources.get(placement.design_id)
                if source is None:
                    source = CoverSource(
                        _design_file_for(placement.design_id, design_paths)
                    )
                    sources[placement.design_id] = source
                _draw_placement(page, placement, source)
        doc.set_metadata(
            {
                "title": "Printly imposition",
                "author": "Printly",
                "subject": result.algorithm_version,
                "creator": "Printly",
                "producer": "Printly",
                "creationDate": _FIXED_PDF_DATE,
                "modDate": _FIXED_PDF_DATE,
            }
        )
        doc.save(str(output), garbage=4, deflate=True, no_new_id=True)
    finally:
        for source in sources.values():
            source.close()
        doc.close()
    return output


def _as_dict(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"invalid imposition payload {label}")
    return cast(dict[str, object], value)


def _as_int(data: dict[str, object], key: str) -> int:
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"invalid imposition payload field {key}")
    return value


def _as_number(data: dict[str, object], key: str) -> float:
    value = data.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ValueError(f"invalid imposition payload field {key}")
    return float(value)


def _as_bool(data: dict[str, object], key: str) -> bool:
    value = data.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"invalid imposition payload field {key}")
    return value


def _as_str(data: dict[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"invalid imposition payload field {key}")
    return value


def _placement_from_payload(value: object) -> Placement:
    data = _as_dict(value, "placement")
    return Placement(
        design_id=_as_int(data, "design_id"),
        sheet_index=_as_int(data, "sheet_index"),
        x_mm=_as_number(data, "x_mm"),
        y_mm=_as_number(data, "y_mm"),
        width_mm=_as_number(data, "width_mm"),
        height_mm=_as_number(data, "height_mm"),
        rotated=_as_bool(data, "rotated"),
    )


def _cut_line_from_payload(value: object) -> CutLine:
    data = _as_dict(value, "cut_line")
    return CutLine(
        orientation=_as_str(data, "orientation"),
        position_mm=_as_number(data, "position_mm"),
        from_mm=_as_number(data, "from_mm"),
        to_mm=_as_number(data, "to_mm"),
    )


def _sheet_from_payload(value: object) -> Sheet:
    data = _as_dict(value, "sheet")
    placements_raw = data.get("placements")
    cut_lines_raw = data.get("cut_lines")
    if not isinstance(placements_raw, list) or not isinstance(cut_lines_raw, list):
        raise ValueError("invalid imposition payload lists")
    return Sheet(
        index=_as_int(data, "index"),
        placements=[_placement_from_payload(item) for item in cast(list[object], placements_raw)],
        cut_lines=[_cut_line_from_payload(item) for item in cast(list[object], cut_lines_raw)],
    )


def imposition_result_from_payload(payload: dict[str, object]) -> ImpositionResult:
    """Rebuild the frozen result saved on an ImpositionRun row."""
    sheets_raw = payload.get("sheets")
    capacity_raw = payload.get("per_sheet_capacity")
    warnings_raw = payload.get("warnings")
    if (
        not isinstance(sheets_raw, list)
        or not isinstance(capacity_raw, dict)
        or not isinstance(warnings_raw, list)
    ):
        raise ValueError("invalid imposition result payload")
    capacity_dict = cast(dict[object, object], capacity_raw)
    per_sheet_capacity: dict[int, int] = {}
    for key, value in capacity_dict.items():
        if isinstance(key, int) and not isinstance(key, bool):
            design_id = key
        elif isinstance(key, str) and key.isdecimal():
            design_id = int(key)
        else:
            raise ValueError("invalid per_sheet_capacity key")
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError("invalid per_sheet_capacity value")
        per_sheet_capacity[design_id] = value
    utilization_raw = payload.get("utilization_percent")
    utilization: float = 0.0
    if isinstance(utilization_raw, int | float) and not isinstance(utilization_raw, bool):
        utilization = utilization_raw
    return ImpositionResult(
        sheets=[_sheet_from_payload(item) for item in cast(list[object], sheets_raw)],
        sheet_count=_as_int(payload, "sheet_count"),
        per_sheet_capacity=per_sheet_capacity,
        utilization_percent=utilization,
        waste_mm2=_as_int(payload, "waste_mm2"),
        algorithm_version=_as_str(payload, "algorithm_version"),
        warnings=[str(item) for item in cast(list[object], warnings_raw)],
    )


def sheet_size_from_request_payload(payload: dict[str, object]) -> tuple[int, int]:
    return _as_int(payload, "sheet_width_mm"), _as_int(payload, "sheet_height_mm")


def render_print_file_from_payload(
    payload: dict[str, object],
    out_path: str | Path,
    sheet_width_mm: int,
    sheet_height_mm: int,
    design_paths: dict[int, str] | None = None,
    collapse_sheets: bool = False,
) -> Path:
    return render_print_file(
        imposition_result_from_payload(payload),
        out_path,
        sheet_width_mm,
        sheet_height_mm,
        design_paths=design_paths,
        collapse_sheets=collapse_sheets,
    )
