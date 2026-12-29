"""Print-ready PDF renderer for an ImpositionResult (G-11, G-7, I-2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import fitz

from shop.adapters.db.models import Design, SheetSize
from shop.domain.imposition import CutLine, ImpositionResult, Placement, Sheet

# PyMuPDF objects are untyped at this adapter boundary; Any is confined to this module.
_MM_PER_INCH = 25.4
_POINTS_PER_INCH = 72
_FIXED_PDF_DATE = "D:20000101000000Z"


def _mm_to_pt(length_mm: int) -> float:
    return length_mm * _POINTS_PER_INCH / _MM_PER_INCH


def _active_sheet_size_mm() -> tuple[int, int]:
    sheet_size = SheetSize.objects.filter(is_active=True).order_by("-created_at").first()
    if sheet_size is None:
        raise ValueError("no active SheetSize row")
    return int(sheet_size.width_mm), int(sheet_size.height_mm)


def _design_file_for(design_id: int) -> str:
    design = Design.objects.filter(pk=design_id).first()
    if design is None:
        raise FileNotFoundError(f"design {design_id} not found")
    return str(design.file)


def _draw_placement(
    page: Any,
    placement: Placement,
    design_path: str,
    source_docs: dict[int, Any],
    design_id: int,
) -> None:
    rect = fitz.Rect(
        _mm_to_pt(placement.x_mm),
        _mm_to_pt(placement.y_mm),
        _mm_to_pt(placement.x_mm + placement.width_mm),
        _mm_to_pt(placement.y_mm + placement.height_mm),
    )
    if Path(design_path).suffix.lower() == ".pdf":
        source_doc = source_docs.get(design_id)
        if source_doc is None:
            source_doc = fitz.open(design_path)
            source_docs[design_id] = source_doc
        page.show_pdf_page(rect, source_doc, 0, rotate=90 if placement.rotated else 0)
    else:
        page.insert_image(rect, filename=design_path, rotate=90 if placement.rotated else 0)


def render_print_file(result: ImpositionResult, out_path: str | Path) -> Path:
    """Render one page per sheet at the active SheetSize, byte-identically for the same run."""
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    width_mm, height_mm = _active_sheet_size_mm()
    source_docs: dict[int, Any] = {}
    doc = fitz.open()
    try:
        for sheet in result.sheets:
            page = doc.new_page(width=_mm_to_pt(width_mm), height=_mm_to_pt(height_mm))
            for placement in sheet.placements:
                design_path = _design_file_for(placement.design_id)
                _draw_placement(page, placement, design_path, source_docs, placement.design_id)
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
        for source_doc in source_docs.values():
            source_doc.close()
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
        x_mm=_as_int(data, "x_mm"),
        y_mm=_as_int(data, "y_mm"),
        width_mm=_as_int(data, "width_mm"),
        height_mm=_as_int(data, "height_mm"),
        rotated=_as_bool(data, "rotated"),
    )


def _cut_line_from_payload(value: object) -> CutLine:
    data = _as_dict(value, "cut_line")
    return CutLine(
        orientation=_as_str(data, "orientation"),
        position_mm=_as_int(data, "position_mm"),
        from_mm=_as_int(data, "from_mm"),
        to_mm=_as_int(data, "to_mm"),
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


def render_print_file_from_payload(payload: dict[str, object], out_path: str | Path) -> Path:
    return render_print_file(imposition_result_from_payload(payload), out_path)
