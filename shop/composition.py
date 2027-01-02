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
    SettingChange,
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
from shop.application import use_cases
from shop.application.settings import (
    FieldChange,
    PaperDraft,
    PriceRuleDraft,
    ShopSettingsDraft,
    active_value_label,
    card_size_log_values,
    changed_fields,
    paper_draft_log_values,
    paper_log_values,
    price_rule_draft_log_values,
    price_rule_log_values,
    shop_settings_draft_log_values,
    shop_settings_log_values,
    validate_layout_for_card_sizes,
    validate_service_layout,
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


def all_paper_types() -> list[PaperType]:
    papers: list[PaperType] = list(PaperType.objects.order_by("pk"))
    return papers


def all_templates() -> list[Template]:
    templates: list[Template] = list(Template.objects.order_by("card_type", "name", "pk"))
    return templates


def get_template(template_id: int) -> Template | None:
    template: Template | None = Template.objects.filter(pk=template_id).first()
    return template


def active_card_size_map() -> dict[str, CardSize]:
    sizes: dict[str, CardSize] = {}
    for card_type in card_type_values():
        card_size = active_card_size(card_type)
        if card_size is not None:
            sizes[card_type] = card_size
    return sizes


def current_layout_basis() -> tuple[int, int, Margins, int]:
    settings_row = get_shop_settings()
    sheet_size = active_sheet_size()
    sheet_width_mm = int(sheet_size.width_mm) if sheet_size is not None else 480
    sheet_height_mm = int(sheet_size.height_mm) if sheet_size is not None else 330
    margins_raw = (settings_row.margins or {}) if settings_row is not None else {}
    margins = Margins(
        top_mm=int(margins_raw.get("top_mm", 6)),
        right_mm=int(margins_raw.get("right_mm", 6)),
        bottom_mm=int(margins_raw.get("bottom_mm", 6)),
        left_mm=int(margins_raw.get("left_mm", 6)),
    )
    gap_mm = int(settings_row.gap_mm) if settings_row is not None else 3
    return sheet_width_mm, sheet_height_mm, margins, gap_mm


def _paper_model_log_values(paper: PaperType) -> dict[str, str]:
    stock = paper.stock_sheets
    stock_value = None if stock is None else int(stock)
    return paper_log_values(
        name=str(paper.name),
        price_per_sheet_piasters=int(paper.price_per_sheet_piasters),
        stock_sheets=stock_value,
        low_stock_threshold_sheets=int(paper.low_stock_threshold_sheets),
        is_active=bool(paper.is_active),
    )


def _record_setting_changes(
    *,
    changed_by: str,
    section: str,
    entity_type: str,
    entity_id: int | None,
    changes: Iterable[FieldChange],
) -> None:
    for change in changes:
        SettingChange.objects.create(
            changed_by=changed_by,
            section=section,
            entity_type=entity_type,
            entity_id=entity_id,
            field_key=change.field_key,
            old_value=change.old_value,
            new_value=change.new_value,
        )


def create_paper_type(draft: PaperDraft, *, changed_by: str) -> PaperType:
    old_values = {
        "name": "",
        "price_per_sheet_piasters": "0.00",
        "stock_sheets": "",
        "low_stock_threshold_sheets": "0",
        "is_active": active_value_label(False),
    }
    changes = changed_fields(old_values, paper_draft_log_values(draft))
    with transaction.atomic():
        paper = cast(
            PaperType,
            PaperType.objects.create(
                name=draft.name,
                price_per_sheet_piasters=draft.price_per_sheet_piasters,
                stock_sheets=draft.stock_sheets,
                low_stock_threshold_sheets=draft.low_stock_threshold_sheets,
                is_active=draft.is_active,
            ),
        )
        _record_setting_changes(
            changed_by=changed_by,
            section="papers",
            entity_type="paper",
            entity_id=int(paper.pk),
            changes=changes,
        )
    return paper


def update_paper_type(
    paper: PaperType,
    draft: PaperDraft,
    *,
    changed_by: str,
) -> list[FieldChange]:
    changes = changed_fields(_paper_model_log_values(paper), paper_draft_log_values(draft))
    if not changes:
        return []
    with transaction.atomic():
        paper.name = draft.name
        paper.price_per_sheet_piasters = draft.price_per_sheet_piasters
        paper.stock_sheets = draft.stock_sheets
        paper.low_stock_threshold_sheets = draft.low_stock_threshold_sheets
        paper.is_active = draft.is_active
        paper.save(
            update_fields=[
                "name",
                "price_per_sheet_piasters",
                "stock_sheets",
                "low_stock_threshold_sheets",
                "is_active",
                "updated_at",
            ]
        )
        _record_setting_changes(
            changed_by=changed_by,
            section="papers",
            entity_type="paper",
            entity_id=int(paper.pk),
            changes=changes,
        )
    return changes


def set_paper_active(
    paper: PaperType,
    is_active: bool,
    *,
    changed_by: str,
) -> list[FieldChange]:
    old_values = _paper_model_log_values(paper)
    new_values = dict(old_values)
    new_values["is_active"] = active_value_label(is_active)
    changes = changed_fields(old_values, new_values)
    if not changes:
        return []
    with transaction.atomic():
        paper.is_active = is_active
        paper.save(update_fields=["is_active", "updated_at"])
        _record_setting_changes(
            changed_by=changed_by,
            section="papers",
            entity_type="paper",
            entity_id=int(paper.pk),
            changes=changes,
        )
    return changes


def save_card_sizes(
    sizes: Mapping[str, tuple[int, int]],
    *,
    changed_by: str,
) -> list[FieldChange]:
    final_sizes = {
        card_type: (int(row.width_mm), int(row.height_mm))
        for card_type, row in active_card_size_map().items()
    }
    final_sizes.update(sizes)
    sheet_width_mm, sheet_height_mm, margins, gap_mm = current_layout_basis()
    validate_layout_for_card_sizes(
        sheet_width_mm=sheet_width_mm,
        sheet_height_mm=sheet_height_mm,
        margins=margins,
        gap_mm=gap_mm,
        card_sizes=final_sizes,
    )
    all_changes: list[FieldChange] = []
    with transaction.atomic():
        for card_type, (width_mm, height_mm) in sizes.items():
            active_row = active_card_size(card_type)
            new_values = card_size_log_values(card_type, width_mm, height_mm)
            if active_row is None:
                old_values = {
                    f"width_mm_{card_type}": "",
                    f"height_mm_{card_type}": "",
                }
                changes = changed_fields(old_values, new_values)
                created = cast(
                    CardSize,
                    CardSize.objects.create(
                        card_type=card_type,
                        width_mm=width_mm,
                        height_mm=height_mm,
                        is_active=True,
                    ),
                )
                _record_setting_changes(
                    changed_by=changed_by,
                    section="card_sizes",
                    entity_type="card_size",
                    entity_id=int(created.pk),
                    changes=changes,
                )
                all_changes.extend(changes)
                continue
            old_values = card_size_log_values(
                card_type,
                int(active_row.width_mm),
                int(active_row.height_mm),
            )
            changes = changed_fields(old_values, new_values)
            if not changes:
                continue
            active_row.width_mm = width_mm
            active_row.height_mm = height_mm
            active_row.save(update_fields=["width_mm", "height_mm", "updated_at"])
            _record_setting_changes(
                changed_by=changed_by,
                section="card_sizes",
                entity_type="card_size",
                entity_id=int(active_row.pk),
                changes=changes,
            )
            all_changes.extend(changes)
    return all_changes


def _price_rule_model_log_values(rule: PriceRule) -> dict[str, str]:
    return price_rule_log_values(
        margin_percent=int(rule.margin_percent),
        rounding_step_piasters=int(rule.rounding_step_piasters),
        minimum_price_piasters=int(rule.minimum_price_piasters),
        deposit_percent=int(rule.deposit_percent),
    )


def save_price_rule(
    draft: PriceRuleDraft,
    *,
    changed_by: str,
) -> tuple[PriceRule, list[FieldChange]]:
    with transaction.atomic():
        settings_row = ensure_shop_settings()
        old_rule = price_rule_for_settings(settings_row)
        if old_rule is not None:
            old_values = _price_rule_model_log_values(old_rule)
        else:
            old_values = {
                "margin_percent": "",
                "rounding_step_piasters": "",
                "minimum_price_piasters": "",
                "deposit_percent": "",
            }
        changes = changed_fields(old_values, price_rule_draft_log_values(draft))
        if not changes and old_rule is not None:
            return old_rule, []
        new_rule = cast(
            PriceRule,
            PriceRule.objects.create(
                margin_percent=draft.margin_percent,
                rounding_step_piasters=draft.rounding_step_piasters,
                minimum_price_piasters=draft.minimum_price_piasters,
                deposit_percent=draft.deposit_percent,
                is_active=True,
            ),
        )
        if old_rule is not None and old_rule.pk != new_rule.pk:
            old_rule.is_active = False
            old_rule.save(update_fields=["is_active", "updated_at"])
        settings_row.default_price_rule = new_rule
        settings_row.save(update_fields=["default_price_rule", "updated_at"])
        _record_setting_changes(
            changed_by=changed_by,
            section="price_rule",
            entity_type="price_rule",
            entity_id=int(new_rule.pk),
            changes=changes,
        )
    return new_rule, changes


def _shop_settings_model_log_values(
    settings_row: ShopSettings,
    sheet_size: SheetSize | None,
) -> dict[str, str]:
    margins = settings_row.margins or {}
    sheet_width_mm = int(sheet_size.width_mm) if sheet_size is not None else 480
    sheet_height_mm = int(sheet_size.height_mm) if sheet_size is not None else 330
    return shop_settings_log_values(
        shop_name=str(settings_row.shop_name),
        shop_phone=str(settings_row.shop_phone),
        shop_address=str(settings_row.shop_address),
        sheet_width_mm=sheet_width_mm,
        sheet_height_mm=sheet_height_mm,
        margin_top_mm=int(margins.get("top_mm", 6)),
        margin_right_mm=int(margins.get("right_mm", 6)),
        margin_bottom_mm=int(margins.get("bottom_mm", 6)),
        margin_left_mm=int(margins.get("left_mm", 6)),
        gap_mm=int(settings_row.gap_mm),
        service_margin_mm=int(settings_row.service_margin_mm),
        service_gap_mm=int(settings_row.service_gap_mm),
        max_copies=int(settings_row.max_copies),
        max_images=int(settings_row.max_images),
        max_sheets=int(settings_row.max_sheets),
        max_quantity_cards=int(settings_row.max_quantity_cards),
    )


def save_shop_settings(
    draft: ShopSettingsDraft,
    *,
    changed_by: str,
) -> list[FieldChange]:
    draft_margins = Margins(
        top_mm=draft.margin_top_mm,
        right_mm=draft.margin_right_mm,
        bottom_mm=draft.margin_bottom_mm,
        left_mm=draft.margin_left_mm,
    )
    active_sizes = {
        card_type: (int(row.width_mm), int(row.height_mm))
        for card_type, row in active_card_size_map().items()
    }
    validate_layout_for_card_sizes(
        sheet_width_mm=draft.sheet_width_mm,
        sheet_height_mm=draft.sheet_height_mm,
        margins=draft_margins,
        gap_mm=draft.gap_mm,
        card_sizes=active_sizes,
    )
    validate_service_layout(
        sheet_width_mm=draft.sheet_width_mm,
        sheet_height_mm=draft.sheet_height_mm,
        service_margin_mm=draft.service_margin_mm,
        service_gap_mm=draft.service_gap_mm,
    )
    with transaction.atomic():
        settings_row = ensure_shop_settings()
        sheet_size = active_sheet_size()
        old_values = _shop_settings_model_log_values(settings_row, sheet_size)
        changes = changed_fields(old_values, shop_settings_draft_log_values(draft))
        if not changes:
            return []
        if sheet_size is None:
            SheetSize.objects.create(
                width_mm=draft.sheet_width_mm,
                height_mm=draft.sheet_height_mm,
                is_active=True,
            )
        else:
            sheet_size.width_mm = draft.sheet_width_mm
            sheet_size.height_mm = draft.sheet_height_mm
            sheet_size.save(update_fields=["width_mm", "height_mm", "updated_at"])
        settings_row.shop_name = draft.shop_name
        settings_row.shop_phone = draft.shop_phone
        settings_row.shop_address = draft.shop_address
        settings_row.margins = draft.margins
        settings_row.gap_mm = draft.gap_mm
        settings_row.service_margin_mm = draft.service_margin_mm
        settings_row.service_gap_mm = draft.service_gap_mm
        settings_row.max_copies = draft.max_copies
        settings_row.max_images = draft.max_images
        settings_row.max_sheets = draft.max_sheets
        settings_row.max_quantity_cards = draft.max_quantity_cards
        settings_row.save(
            update_fields=[
                "shop_name",
                "shop_phone",
                "shop_address",
                "margins",
                "gap_mm",
                "service_margin_mm",
                "service_gap_mm",
                "max_copies",
                "max_images",
                "max_sheets",
                "max_quantity_cards",
                "updated_at",
            ]
        )
        _record_setting_changes(
            changed_by=changed_by,
            section="shop",
            entity_type="shop_settings",
            entity_id=int(settings_row.pk),
            changes=changes,
        )
    return changes


def set_template_active(
    template: Template,
    is_active: bool,
    *,
    changed_by: str,
) -> list[FieldChange]:
    old_values = {"is_active": active_value_label(bool(template.is_active))}
    new_values = {"is_active": active_value_label(is_active)}
    changes = changed_fields(old_values, new_values)
    if not changes:
        return []
    with transaction.atomic():
        template.is_active = is_active
        template.save(update_fields=["is_active", "updated_at"])
        _record_setting_changes(
            changed_by=changed_by,
            section="templates",
            entity_type="template",
            entity_id=int(template.pk),
            changes=changes,
        )
    return changes


def recent_setting_changes(limit: int = 50) -> list[SettingChange]:
    rows: list[SettingChange] = list(
        SettingChange.objects.order_by("-changed_at", "-pk")[:limit]
    )
    return rows


def delete_order(order: Order) -> None:
    with transaction.atomic():
        order.refresh_from_db()
        use_cases.restore_stock_on_order_deletion(order)
        Approval.objects.filter(order=order).delete()
        PreviewVersion.objects.filter(order=order).delete()
        Design.objects.filter(order=order).delete()
        order.delete()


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
    margins: Margins,
    gap_mm: float,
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
            margin_top_mm=margins.top_mm,
            margin_right_mm=margins.right_mm,
            margin_bottom_mm=margins.bottom_mm,
            margin_left_mm=margins.left_mm,
            gap_mm=gap_mm,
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
    margins: Margins | None = None,
    gap_mm: float | None = None,
) -> dict[str, object]:
    """Compute grid layout info for a service job.

    Returns columns, rows, capacity per sheet, sheets needed, and the count
    on the last sheet. Uses the margins and gap given for the run, or the
    service defaults (4 mm margins, 2 mm gap) when none are given.
    """
    result = compute_service_imposition(
        width_mm=width_mm,
        height_mm=height_mm,
        quantity=quantity,
        sheet_width_mm=sheet_width_mm,
        sheet_height_mm=sheet_height_mm,
        margins=margins,
        gap_mm=gap_mm,
    )
    first_sheet = result.sheets[0]
    capacity = result.per_sheet_capacity[1]
    return {
        "columns": len({placement.x_mm for placement in first_sheet.placements}),
        "rows": len({placement.y_mm for placement in first_sheet.placements}),
        "capacity_per_sheet": capacity,
        "sheets_needed": result.sheet_count,
        "last_sheet_count": len(result.sheets[-1].placements),
    }


def get_service_margins() -> Margins:
    """Return the shop's default service margins (4 mm each unless changed)."""
    settings_row = get_shop_settings()
    margin_mm = float(settings_row.service_margin_mm) if settings_row is not None else 4.0
    return Margins(
        top_mm=margin_mm,
        right_mm=margin_mm,
        bottom_mm=margin_mm,
        left_mm=margin_mm,
    )


def get_service_gap_mm() -> float:
    """Return the shop's default service gap (2 mm unless changed)."""
    settings_row = get_shop_settings()
    return float(settings_row.service_gap_mm) if settings_row is not None else 2.0


def compute_service_imposition(
    width_mm: int,
    height_mm: int,
    quantity: int,
    sheet_width_mm: int,
    sheet_height_mm: int,
    margins: Margins | None = None,
    gap_mm: float | None = None,
) -> ImpositionResult:
    """Run grid-v2 imposition for a service job with copies of one image size.

    Uses the margins and gap given for the run, or the service defaults
    (4 mm margins, 2 mm gap) when none are given.
    """
    if margins is None:
        margins = get_service_margins()
    if gap_mm is None:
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
                rotation_allowed=False,
            )
        ],
        constraints=Constraints(
            margins_mm=margins,
            gap_mm=gap_mm,
        ),
        algorithm_version="grid-v2",
    )
    return impose(request)


def compute_service_multi_imposition(
    *,
    image_count: int,
    width_mm: int,
    height_mm: int,
    sheet_width_mm: int,
    sheet_height_mm: int,
    margins: Margins | None = None,
    gap_mm: float | None = None,
) -> ImpositionResult:
    """Run grid-v2 imposition for a multi-image service job without rotation."""
    if margins is None:
        margins = get_service_margins()
    if gap_mm is None:
        gap_mm = get_service_gap_mm()
    request = ImpositionRequest(
        sheet_width_mm=sheet_width_mm,
        sheet_height_mm=sheet_height_mm,
        items=[
            Item(
                design_id=index + 1,
                width_mm=width_mm,
                height_mm=height_mm,
                quantity=1,
                rotation_allowed=False,
            )
            for index in range(image_count)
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
