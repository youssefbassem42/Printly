"""Composition root for the real stage-5 adapters.

Only this module wires concrete database and renderer adapters to the
application use cases. The interface imports use cases and this module, never
an adapter directly.
"""

from __future__ import annotations

import base64
import mimetypes
from collections.abc import Iterable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, cast

import fitz
from django.conf import settings as django_settings
from django.db import transaction
from django.utils import timezone

from shop.adapters.db.models import (
    Approval,
    CardSize,
    CardType,
    Customer,
    Design,
    ExceptionEvent,
    ImpositionRun,
    PaperType,
    Payment,
    PriceRule,
    ServiceRun,
    SheetSize,
    ShopSettings,
    Template,
)
from shop.adapters.db.models import Order as Order
from shop.adapters.db.models import PreviewVersion as PreviewVersion
from shop.adapters.printing import PrinterUnavailable
from shop.adapters.printing import printing_available as system_printing_available
from shop.adapters.printing import send_to_default_printer as system_send_to_default_printer
from shop.adapters.render.design_pdf import design_effective_dpi as design_effective_dpi_file
from shop.adapters.render.design_pdf import (
    render_design_file,
    render_design_preview,
)
from shop.adapters.render.invoice_pdf import render_invoice
from shop.adapters.render.print_pdf import (
    imposition_result_from_payload,
    render_print_file,
    sheet_size_from_request_payload,
)
from shop.domain.imposition import (
    Constraints,
    ImpositionRequest,
    ImpositionResult,
    ImpossibleLayout,
    Item,
    Margins,
    impose,
)

_MM_PER_INCH = 25.4
_POINTS_PER_INCH = 72


def now() -> datetime:
    return cast(datetime, timezone.now())


def atomic_block() -> AbstractContextManager[object]:
    return cast(AbstractContextManager[object], transaction.atomic())


def today() -> date:
    return cast(date, timezone.localdate())


def shop_files_dir() -> Path:
    return Path(str(django_settings.SHOP_FILES_DIR))


def get_shop_settings() -> ShopSettings | None:
    row: ShopSettings | None = ShopSettings.objects.filter(pk=1).first()
    return row


def ensure_shop_settings() -> ShopSettings:
    """Return the shop settings row, creating defaults if it does not exist."""
    row = get_shop_settings()
    if row is not None:
        return row
    return cast(
        ShopSettings,
        ShopSettings.objects.create(
            pk=1,
            shop_name="المطبعة",
            gap_mm=3,
            margins={"top_mm": 6, "right_mm": 6, "bottom_mm": 6, "left_mm": 6},
        ),
    )


def card_type_values() -> tuple[str, ...]:
    return tuple(str(value) for value, _label in CardType.choices)


def customer_factory(*, name: str, phone: str) -> Customer:
    return cast(Customer, Customer.objects.create(name=name, phone=phone))


def get_customer(customer_id: int) -> Customer | None:
    customer: Customer | None = Customer.objects.filter(pk=customer_id).first()
    return customer


def get_order(order_id: int) -> Order | None:
    order: Order | None = Order.objects.filter(pk=order_id).first()
    return order


def get_recent_orders(limit: int = 10) -> list[Order]:
    rows: list[Order] = list(Order.objects.order_by("-created_at", "-pk")[:limit])
    return rows


def order_factory(
    *,
    customer: object,
    card_type: str,
    religion: str = "",
    quantity_cards: int,
    paper_type: object,
    status: str,
    deposit_percent_override: int | None = None,
) -> Order:
    return cast(
        Order,
        Order.objects.create(
            customer=customer,
            card_type=card_type,
            religion=religion,
            quantity_cards=quantity_cards,
            paper_type=paper_type,
            status=status,
            deposit_percent_override=deposit_percent_override,
        ),
    )


def design_factory(
    *,
    order: object,
    template: object | None,
    file: str,
    width_mm: int,
    height_mm: int,
    bleed_mm: int,
    rotation_allowed: bool,
) -> Design:
    return cast(
        Design,
        Design.objects.create(
            order=order,
            template=template,
            file=file,
            width_mm=width_mm,
            height_mm=height_mm,
            bleed_mm=bleed_mm,
            rotation_allowed=rotation_allowed,
        ),
    )


def get_design(design_id: int) -> Design | None:
    design: Design | None = Design.objects.filter(pk=design_id).first()
    return design


def latest_design(order: Order) -> Design | None:
    design: Design | None = (
        Design.objects.filter(order=order).order_by("-created_at", "-pk").first()
    )
    return design


def payment_factory(
    *,
    order: object,
    kind: str,
    amount_piasters: int,
    paid_at: datetime,
    recorded_by: str,
) -> Payment:
    return cast(
        Payment,
        Payment.objects.create(
            order=order,
            kind=kind,
            amount_piasters=amount_piasters,
            paid_at=paid_at,
            recorded_by=recorded_by,
        ),
    )


def payments_for_order(order: Order) -> list[Payment]:
    rows: list[Payment] = list(Payment.objects.filter(order=order).order_by("paid_at", "pk"))
    return rows


def exception_factory(
    *,
    order: object,
    kind: str,
    payload_json: dict[str, object],
) -> ExceptionEvent:
    return cast(
        ExceptionEvent,
        ExceptionEvent.objects.create(
            order=order,
            kind=kind,
            payload_json=payload_json,
        ),
    )


def preview_factory(
    *,
    order: object,
    version_no: int,
    design: object,
    note: str,
) -> PreviewVersion:
    return cast(
        PreviewVersion,
        PreviewVersion.objects.create(
            order=order,
            version_no=version_no,
            design=design,
            note=note,
        ),
    )


def approval_factory(
    *,
    order: object,
    preview_version: object,
    approved_by: str,
    approved_at: datetime,
    channel: str,
) -> Approval:
    return cast(
        Approval,
        Approval.objects.create(
            order=order,
            preview_version=preview_version,
            approved_by=approved_by,
            approved_at=approved_at,
            channel=channel,
        ),
    )


def get_latest_preview(order: Order) -> PreviewVersion | None:
    preview: PreviewVersion | None = (
        PreviewVersion.objects.filter(order=order).order_by("-version_no").first()
    )
    return preview


def next_version_no(order: Order) -> int:
    current = (
        PreviewVersion.objects.filter(order=order)
        .order_by("-version_no")
        .values_list("version_no", flat=True)
        .first()
    )
    return int(current or 0) + 1


def get_latest_approval(order: Order) -> Approval | None:
    approval: Approval | None = (
        Approval.objects.filter(order=order).order_by("-created_at", "-pk").first()
    )
    return approval


def active_paper_types() -> list[PaperType]:
    papers: list[PaperType] = list(PaperType.objects.filter(is_active=True).order_by("pk"))
    return papers


def get_active_paper_type(paper_type_id: int) -> PaperType | None:
    paper: PaperType | None = PaperType.objects.filter(pk=paper_type_id, is_active=True).first()
    return paper


def get_paper_type(paper_type_id: int) -> PaperType | None:
    paper: PaperType | None = PaperType.objects.filter(pk=paper_type_id).first()
    return paper


def active_card_size(card_type: str) -> CardSize | None:
    card_size: CardSize | None = (
        CardSize.objects.filter(card_type=card_type, is_active=True)
        .order_by("-created_at", "-pk")
        .first()
    )
    return card_size


def active_sheet_size() -> SheetSize | None:
    sheet_size: SheetSize | None = (
        SheetSize.objects.filter(is_active=True).order_by("-created_at", "-pk").first()
    )
    return sheet_size


def ensure_sheet_size() -> SheetSize:
    """Return the active sheet size, creating a default 480x330 mm sheet if missing."""
    sheet_size = active_sheet_size()
    if sheet_size is not None:
        return sheet_size
    return cast(
        SheetSize,
        SheetSize.objects.create(width_mm=480, height_mm=330, is_active=True),
    )


def active_template_for_card_type(card_type: str) -> Template | None:
    template: Template | None = (
        Template.objects.filter(card_type=card_type, is_active=True)
        .order_by("-created_at", "-pk")
        .first()
    )
    return template


def active_templates_for_card_type(card_type: str) -> list[Template]:
    templates: list[Template] = list(
        Template.objects.filter(card_type=card_type, is_active=True).order_by("name")
    )
    return templates


def template_fields_for_template(template: Template) -> list[dict[str, object]]:
    """Return the field definitions for a template, as dicts.

    Falls back to the fixed card-data fields when the template has no fields.
    """
    fields = list(template.fields.all())
    if fields:
        return [
            {
                "name": f.name,
                "label": f.label,
                "field_type": f.field_type,
                "required": f.required,
                "position_x_mm": f.position_x_mm,
                "position_y_mm": f.position_y_mm,
                "font_size_pt": f.font_size_pt,
                "alignment": f.alignment,
                "phrase_text": f.phrase_text,
                "religion_value": f.religion_value,
            }
            for f in fields
        ]
    from shop.interface.card_fields import card_fields_for_card_type

    return [
        {
            "name": field.name,
            "label": field.label,
            "field_type": "text",
            "required": True,
            "position_x_mm": None,
            "position_y_mm": None,
            "font_size_pt": 18,
            "alignment": "right",
            "phrase_text": "",
            "religion_value": "",
        }
        for field in card_fields_for_card_type(str(template.card_type))
    ]


def price_rule_for_settings(shop_settings: ShopSettings) -> PriceRule | None:
    rule_id = shop_settings.default_price_rule_id
    if rule_id:
        rule: PriceRule | None = PriceRule.objects.filter(pk=rule_id).first()
        return rule
    active_rule: PriceRule | None = (
        PriceRule.objects.filter(is_active=True).order_by("-created_at", "-pk").first()
    )
    return active_rule


def deactivate_current_runs(order: Order) -> None:
    ImpositionRun.objects.filter(order=order, is_current=True).update(is_current=False)


def run_factory(
    *,
    order: object,
    request_json: dict[str, object],
    result_json: dict[str, object],
    sheet_count: int,
    copy_count: int,
    is_current: bool,
    algorithm_version: str,
) -> ImpositionRun:
    return cast(
        ImpositionRun,
        ImpositionRun.objects.create(
            order=order,
            request_json=request_json,
            result_json=result_json,
            sheet_count=sheet_count,
            copy_count=copy_count,
            is_current=is_current,
            algorithm_version=algorithm_version,
        ),
    )


def get_current_run(order: Order) -> ImpositionRun | None:
    run: ImpositionRun | None = (
        ImpositionRun.objects.filter(order=order, is_current=True)
        .order_by("-created_at", "-pk")
        .first()
    )
    return run


def save_run_print_file_path(run: object, path: str) -> None:
    run_model = cast(ImpositionRun, run)
    run_model.print_file_path = path
    run_model.save(update_fields=["print_file_path", "updated_at"])


def print_file_exists(path: str) -> bool:
    return bool(path) and Path(path).is_file()


def generate_design_file(
    order: Order,
    card_type: str,
    card_data: Mapping[str, str],
) -> tuple[str, int, int]:
    card_size = active_card_size(card_type)
    if card_size is None:
        raise ValueError("no active card size for this card type")
    width_mm = int(card_size.width_mm)
    height_mm = int(card_size.height_mm)
    out_path = shop_files_dir() / "orders" / str(order.pk) / "design.pdf"
    template_row = active_template_for_card_type(card_type)
    template_file = str(template_row.design_file) if template_row is not None else ""
    rendered = render_design_file(
        template_file=template_file,
        card_data=dict(card_data),
        width_mm=width_mm,
        height_mm=height_mm,
        out_path=out_path,
    )
    return str(rendered), width_mm, height_mm


def design_effective_dpi(design: Design) -> int | None:
    return design_effective_dpi_file(
        str(design.file),
        int(design.width_mm),
        int(design.height_mm),
    )


# --- Design upload (DESIGN_UPLOAD_ENABLED demo) -----------------------------

_UPLOAD_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg"}


def save_uploaded_design(uploaded_file: Any) -> str:
    """Store an uploaded design file under shop files and return its path."""
    upload_dir = shop_files_dir() / "design_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    out_path = upload_dir / uploaded_file.name
    with out_path.open("wb") as destination:
        for chunk in uploaded_file.chunks():
            destination.write(chunk)
    return str(out_path)


def read_pdf_size_mm(file_path: str) -> tuple[int, int]:
    """Return the first page size of a PDF as (width_mm, height_mm)."""
    document = fitz.open(file_path)
    try:
        page = document[0]
        width_pt = float(page.rect.width)
        height_pt = float(page.rect.height)
    finally:
        document.close()
    width_mm = round(width_pt * _MM_PER_INCH / _POINTS_PER_INCH)
    height_mm = round(height_pt * _MM_PER_INCH / _POINTS_PER_INCH)
    if width_mm <= 0 or height_mm <= 0:
        raise ValueError("PDF page size is not valid")
    return width_mm, height_mm


def design_fits_sheet(width_mm: int, height_mm: int) -> bool:
    """Return whether a single card of the given size fits the current sheet."""
    sheet_size = active_sheet_size()
    settings_row = get_shop_settings()
    if sheet_size is None or settings_row is None:
        return False
    margins = settings_row.margins or {}
    try:
        impose(
            ImpositionRequest(
                sheet_width_mm=int(sheet_size.width_mm),
                sheet_height_mm=int(sheet_size.height_mm),
                items=[
                    Item(
                        design_id=1,
                        width_mm=width_mm,
                        height_mm=height_mm,
                        quantity=1,
                    )
                ],
                constraints=Constraints(
                    margins_mm=Margins(
                        top_mm=int(margins.get("top_mm", 6)),
                        right_mm=int(margins.get("right_mm", 6)),
                        bottom_mm=int(margins.get("bottom_mm", 6)),
                        left_mm=int(margins.get("left_mm", 6)),
                    ),
                    gap_mm=int(settings_row.gap_mm),
                ),
            )
        )
        return True
    except ImpossibleLayout:
        return False


def design_preview_data_uri(design_file: str) -> str:
    path = Path(design_file)
    payload = render_design_preview(design_file)
    if path.suffix.lower() == ".pdf":
        mime_type = "image/png"
    else:
        mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    encoded = base64.b64encode(payload).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def render_print_file_for_run(order: Order, run: object) -> str:
    run_model = cast(ImpositionRun, run)
    request_payload = cast(dict[str, object], run_model.request_json)
    result_payload = cast(dict[str, object], run_model.result_json)
    sheet_width_mm, sheet_height_mm = sheet_size_from_request_payload(request_payload)
    result = imposition_result_from_payload(result_payload)
    out_path = shop_files_dir() / "orders" / str(order.pk) / f"print-{run_model.pk}.pdf"
    rendered = render_print_file(
        result,
        out_path,
        sheet_width_mm,
        sheet_height_mm,
        collapse_sheets=True,
    )
    return str(rendered)


def build_invoice(
    order: Order,
    payments: Iterable[Payment],
    *,
    invoice_date: date,
) -> Path:
    out_path = shop_files_dir() / "invoices" / f"order-{order.pk}.pdf"
    return render_invoice(order, payments, out_path, invoice_date=invoice_date)


def read_file_bytes(path: Path) -> bytes:
    return path.read_bytes()


def printing_available() -> bool:
    return system_printing_available()


def send_file_to_default_printer(file_path: str) -> bool:
    try:
        system_send_to_default_printer(file_path)
    except (FileNotFoundError, PrinterUnavailable):
        return False
    return True


# --- Services ----------------------------------------------------------------

_SERVICE_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def save_service_image(uploaded_file: Any) -> str:
    """Store an uploaded service image under shop files and return its path."""
    upload_dir = shop_files_dir() / "service_images"
    upload_dir.mkdir(parents=True, exist_ok=True)
    out_path = upload_dir / uploaded_file.name
    with out_path.open("wb") as destination:
        for chunk in uploaded_file.chunks():
            destination.write(chunk)
    return str(out_path)


def create_service_run(
    *,
    user: str,
    service_type: str,
    image_count: int,
    width_cm: int,
    height_cm: int,
    fit_mode: str,
    sheet_count: int,
    paper_type: PaperType,
    total_piasters: int,
    deposit_piasters: int,
    file_path: str,
) -> ServiceRun:
    return cast(
        ServiceRun,
        ServiceRun.objects.create(
            user=user,
            service_type=service_type,
            image_count=image_count,
            width_cm=width_cm,
            height_cm=height_cm,
            fit_mode=fit_mode,
            sheet_count=sheet_count,
            paper_type=paper_type,
            total_piasters=total_piasters,
            deposit_piasters=deposit_piasters,
            file_path=file_path,
        ),
    )


def service_runs() -> list[ServiceRun]:
    rows: list[ServiceRun] = list(ServiceRun.objects.all().order_by("-created_at"))
    return rows


def service_grid_info(
    width_mm: int,
    height_mm: int,
    quantity: int,
    sheet_width_mm: int,
    sheet_height_mm: int,
) -> dict[str, object]:
    """Compute grid layout info for a service job using service defaults.

    Returns columns, rows, capacity per sheet, sheets needed, and the count
    on the last sheet. Uses service-specific margins (default 4 mm) and gap
    (default 2 mm).
    """
    margins = get_service_margins()
    gap_mm = get_service_gap_mm()
    usable_width_mm = sheet_width_mm - margins.left_mm - margins.right_mm
    usable_height_mm = sheet_height_mm - margins.top_mm - margins.bottom_mm

    def _axis_capacity(usable_mm: int, size_mm: int) -> int:
        if size_mm <= 0:
            return 0
        return (usable_mm + gap_mm) // (size_mm + gap_mm)

    # Upright orientation
    cols_upright = _axis_capacity(usable_width_mm, width_mm)
    rows_upright = _axis_capacity(usable_height_mm, height_mm)
    cap_upright = cols_upright * rows_upright

    # Rotated orientation
    cols_rotated = _axis_capacity(usable_width_mm, height_mm)
    rows_rotated = _axis_capacity(usable_height_mm, width_mm)
    cap_rotated = cols_rotated * rows_rotated

    def _sheets_needed(capacity: int) -> int:
        if capacity <= 0:
            return 0
        return -(-quantity // capacity)

    sheets_upright = _sheets_needed(cap_upright)
    sheets_rotated = _sheets_needed(cap_rotated)

    if sheets_rotated < sheets_upright and cap_rotated > 0:
        columns = cols_rotated
        rows = rows_rotated
        capacity = cap_rotated
    else:
        columns = cols_upright
        rows = rows_upright
        capacity = cap_upright

    sheets_needed = _sheets_needed(capacity)
    if sheets_needed > 0 and capacity > 0:
        last_sheet_count = quantity - (sheets_needed - 1) * capacity
    else:
        last_sheet_count = quantity

    return {
        "columns": columns,
        "rows": rows,
        "capacity_per_sheet": capacity,
        "sheets_needed": sheets_needed,
        "last_sheet_count": last_sheet_count,
    }


def get_service_margins() -> Margins:
    """Return the service-specific margins (4 mm each by default)."""
    settings_row = get_shop_settings()
    margins = (settings_row.margins or {}) if settings_row is not None else {}
    default_margin = settings_row.service_margin_mm if settings_row else 4
    return Margins(
        top_mm=int(margins.get("top_mm", default_margin)),
        right_mm=int(margins.get("right_mm", default_margin)),
        bottom_mm=int(margins.get("bottom_mm", default_margin)),
        left_mm=int(margins.get("left_mm", default_margin)),
    )


def get_service_gap_mm() -> int:
    """Return the service-specific gap (2 mm by default)."""
    settings_row = get_shop_settings()
    return int(settings_row.service_gap_mm) if settings_row is not None else 2


def compute_service_imposition(
    width_mm: int,
    height_mm: int,
    quantity: int,
    sheet_width_mm: int,
    sheet_height_mm: int,
) -> ImpositionResult:
    """Run grid-v2 imposition for a service job with copies of one image size.

    Uses service-specific margins (default 4 mm) and gap (default 2 mm).
    """
    margins = get_service_margins()
    gap_mm = get_service_gap_mm()
    request = ImpositionRequest(
        sheet_width_mm=sheet_width_mm,
        sheet_height_mm=sheet_height_mm,
        items=[
            Item(
                design_id=1,
                width_mm=width_mm,
                height_mm=height_mm,
                quantity=quantity,
            )
        ],
        constraints=Constraints(
            margins_mm=margins,
            gap_mm=gap_mm,
        ),
        algorithm_version="grid-v2",
    )
    return impose(request)


def price_service_job(
    sheet_count: int,
    paper_price_piasters: int,
    rule: PriceRule,
) -> tuple[int, int]:
    """Price a service job using the existing pricing engine.

    Returns (total_piasters, deposit_piasters). No design fee for services.
    """
    from shop.domain.pricing import price_order

    quote = price_order(
        _ServiceFacts(design_fee_piasters=0),
        rule,
        paper_price_piasters,
        sheet_count,
    )
    return quote.total_piasters, quote.deposit_piasters


@dataclass(frozen=True)
class _ServiceFacts:
    design_fee_piasters: int
