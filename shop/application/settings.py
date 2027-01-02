"""Validation and pure calculations for the owner settings page."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from shop.application.formatting import (
    card_type_label,
    format_cm_from_mm,
    format_piasters,
    parse_cm_to_mm,
    parse_nonnegative_pounds_to_piasters,
    parse_pounds_to_piasters,
)
from shop.domain.imposition import (
    Constraints,
    ImpositionRequest,
    ImpossibleLayout,
    Item,
    Margins,
    impose,
)
from shop.domain.pricing import PriceQuote, price_order


class SettingsValidationError(ValueError):
    """One or more settings fields are invalid; errors are user-facing Arabic sentences."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


@dataclass(frozen=True)
class PaperDraft:
    name: str
    price_per_sheet_piasters: int
    stock_sheets: int | None
    low_stock_threshold_sheets: int
    is_active: bool


@dataclass(frozen=True)
class PriceRuleDraft:
    margin_percent: int
    rounding_step_piasters: int
    minimum_price_piasters: int
    deposit_percent: int


@dataclass(frozen=True)
class ShopSettingsDraft:
    shop_name: str
    shop_phone: str
    shop_address: str
    sheet_width_mm: int
    sheet_height_mm: int
    margin_top_mm: int
    margin_right_mm: int
    margin_bottom_mm: int
    margin_left_mm: int
    gap_mm: int
    service_margin_mm: int
    service_gap_mm: int
    max_copies: int
    max_images: int
    max_sheets: int
    max_quantity_cards: int

    @property
    def margins(self) -> dict[str, int]:
        return {
            "top_mm": self.margin_top_mm,
            "right_mm": self.margin_right_mm,
            "bottom_mm": self.margin_bottom_mm,
            "left_mm": self.margin_left_mm,
        }


@dataclass(frozen=True)
class FieldChange:
    field_key: str
    old_value: str
    new_value: str


@dataclass(frozen=True)
class _PriceFacts:
    design_fee_piasters: int


def _parse_nonnegative_int(raw: str, label: str, errors: list[str]) -> int | None:
    text = raw.strip()
    if not text or not text.isdecimal():
        errors.append(f"{label} يجب أن يكون عدداً صحيحاً غير سالب.")
        return None
    return int(text)


def _parse_positive_int(raw: str, label: str, errors: list[str]) -> int | None:
    value = _parse_nonnegative_int(raw, label, errors)
    if value is not None and value <= 0:
        errors.append(f"{label} يجب أن يكون عدداً صحيحاً أكبر من صفر.")
        return None
    return value


def _parse_pounds(raw: str, label: str, errors: list[str]) -> int | None:
    try:
        return parse_nonnegative_pounds_to_piasters(raw)
    except ValueError:
        errors.append(f"{label} يجب أن يكون رقماً غير سالب بالجنيه.")
        return None


def _parse_positive_pounds(raw: str, label: str, errors: list[str]) -> int | None:
    try:
        return parse_pounds_to_piasters(raw)
    except ValueError:
        errors.append(f"{label} يجب أن يكون رقماً أكبر من صفر بالجنيه.")
        return None


def _parse_cm(raw: str, label: str, errors: list[str]) -> int | None:
    try:
        return parse_cm_to_mm(raw)
    except ValueError:
        errors.append(
            f"{label} يجب أن يكون رقماً أكبر من صفر بالسنتيمتر بمنزلة عشرية واحدة على الأكثر."
        )
        return None


def validate_paper_fields(fields: Mapping[str, str]) -> PaperDraft:
    errors: list[str] = []
    name = fields.get("name", "").strip()
    if not name:
        errors.append("اسم الورق مطلوب.")
    price = _parse_pounds(fields.get("price_pounds", ""), "سعر الورق", errors)
    stock_raw = fields.get("stock_sheets", "").strip()
    stock: int | None = None
    if stock_raw:
        stock = _parse_nonnegative_int(stock_raw, "المخزون", errors)
    threshold = _parse_nonnegative_int(
        fields.get("low_stock_threshold_sheets", "0"), "حد تنبيه المخزون", errors
    )
    active_raw = fields.get("is_active", "true").strip().lower()
    is_active = active_raw not in {"0", "false", "off", "no"}
    if errors:
        raise SettingsValidationError(errors)
    assert price is not None
    assert threshold is not None
    return PaperDraft(
        name=name,
        price_per_sheet_piasters=price,
        stock_sheets=stock,
        low_stock_threshold_sheets=threshold,
        is_active=is_active,
    )


def validate_card_sizes_fields(
    fields: Mapping[str, str],
    card_types: tuple[str, ...],
) -> dict[str, tuple[int, int]]:
    errors: list[str] = []
    sizes: dict[str, tuple[int, int]] = {}
    for card_type in card_types:
        width_key = f"width_cm_{card_type}"
        height_key = f"height_cm_{card_type}"
        width_raw = fields.get(width_key, "").strip()
        height_raw = fields.get(height_key, "").strip()
        if not width_raw and not height_raw:
            continue
        label = card_type_label(card_type)
        width_mm = _parse_cm(width_raw, f"عرض {label}", errors)
        height_mm = _parse_cm(height_raw, f"ارتفاع {label}", errors)
        if width_mm is not None and height_mm is not None:
            sizes[card_type] = (width_mm, height_mm)
    if not sizes and not errors:
        errors.append("يجب إدخال مقاس واحد على الأقل.")
    if errors:
        raise SettingsValidationError(errors)
    return sizes


def validate_price_rule_fields(fields: Mapping[str, str]) -> PriceRuleDraft:
    errors: list[str] = []
    margin = _parse_nonnegative_int(
        fields.get("margin_percent", ""), "نسبة الربح", errors
    )
    rounding = _parse_positive_pounds(
        fields.get("rounding_step_pounds", ""), "خطوة التقريب", errors
    )
    minimum = _parse_pounds(
        fields.get("minimum_price_pounds", ""), "أقل سعر", errors
    )
    deposit = _parse_nonnegative_int(
        fields.get("deposit_percent", ""), "نسبة العربون", errors
    )
    if deposit is not None and deposit > 100:
        errors.append("نسبة العربون يجب أن تكون من 0 إلى 100.")
    if errors:
        raise SettingsValidationError(errors)
    assert margin is not None
    assert rounding is not None
    assert minimum is not None
    assert deposit is not None
    return PriceRuleDraft(
        margin_percent=margin,
        rounding_step_piasters=rounding,
        minimum_price_piasters=minimum,
        deposit_percent=deposit,
    )


def validate_shop_settings_fields(fields: Mapping[str, str]) -> ShopSettingsDraft:
    errors: list[str] = []
    shop_name = fields.get("shop_name", "").strip()
    if not shop_name:
        errors.append("اسم المطبعة مطلوب.")
    shop_phone = fields.get("shop_phone", "").strip()
    shop_address = fields.get("shop_address", "").strip()
    sheet_width = _parse_positive_int(
        fields.get("sheet_width_mm", ""), "عرض الورقة", errors
    )
    sheet_height = _parse_positive_int(
        fields.get("sheet_height_mm", ""), "ارتفاع الورقة", errors
    )
    top = _parse_nonnegative_int(fields.get("margin_top_mm", ""), "الهامش العلوي", errors)
    right = _parse_nonnegative_int(fields.get("margin_right_mm", ""), "الهامش الأيمن", errors)
    bottom = _parse_nonnegative_int(fields.get("margin_bottom_mm", ""), "الهامش السفلي", errors)
    left = _parse_nonnegative_int(fields.get("margin_left_mm", ""), "الهامش الأيسر", errors)
    gap = _parse_nonnegative_int(fields.get("gap_mm", ""), "الفاصل", errors)
    if gap is not None and gap < 2:
        errors.append("الفاصل يجب ألا يقل عن 2 مم.")
        gap = None
    service_margin = _parse_nonnegative_int(
        fields.get("service_margin_mm", ""), "هامش الخدمات", errors
    )
    service_gap = _parse_nonnegative_int(
        fields.get("service_gap_mm", ""), "فاصل الخدمات", errors
    )
    if service_gap is not None and service_gap < 2:
        errors.append("فاصل الخدمات يجب ألا يقل عن 2 مم.")
        service_gap = None
    max_copies = _parse_positive_int(fields.get("max_copies", ""), "الحد الأقصى للنسخ", errors)
    max_images = _parse_positive_int(fields.get("max_images", ""), "الحد الأقصى للصور", errors)
    max_sheets = _parse_positive_int(fields.get("max_sheets", ""), "الحد الأقصى للأوراق", errors)
    max_cards = _parse_positive_int(
        fields.get("max_quantity_cards", ""), "الحد الأقصى للكروت", errors
    )
    if (
        sheet_width is not None
        and sheet_height is not None
        and top is not None
        and right is not None
        and bottom is not None
        and left is not None
    ):
        import_usable_width = sheet_width - left - right
        import_usable_height = sheet_height - top - bottom
        if import_usable_width <= 0 or import_usable_height <= 0:
            errors.append("الهوامش المحددة تترك مساحة عمل غير صالحة على الورقة.")
    if (
        sheet_width is not None
        and sheet_height is not None
        and service_margin is not None
        and (sheet_width - 2 * service_margin <= 0 or sheet_height - 2 * service_margin <= 0)
    ):
        errors.append("هامش الخدمات المحدد يترك مساحة عمل غير صالحة على الورقة.")
    if errors:
        raise SettingsValidationError(errors)
    assert sheet_width is not None
    assert sheet_height is not None
    assert top is not None
    assert right is not None
    assert bottom is not None
    assert left is not None
    assert gap is not None
    assert service_margin is not None
    assert service_gap is not None
    assert max_copies is not None
    assert max_images is not None
    assert max_sheets is not None
    assert max_cards is not None
    return ShopSettingsDraft(
        shop_name=shop_name,
        shop_phone=shop_phone,
        shop_address=shop_address,
        sheet_width_mm=sheet_width,
        sheet_height_mm=sheet_height,
        margin_top_mm=top,
        margin_right_mm=right,
        margin_bottom_mm=bottom,
        margin_left_mm=left,
        gap_mm=gap,
        service_margin_mm=service_margin,
        service_gap_mm=service_gap,
        max_copies=max_copies,
        max_images=max_images,
        max_sheets=max_sheets,
        max_quantity_cards=max_cards,
    )


def validate_layout_for_card_sizes(
    *,
    sheet_width_mm: int,
    sheet_height_mm: int,
    margins: Margins,
    gap_mm: int,
    card_sizes: Mapping[str, tuple[int, int]],
) -> None:
    errors: list[str] = []
    usable_width_mm = sheet_width_mm - margins.left_mm - margins.right_mm
    usable_height_mm = sheet_height_mm - margins.top_mm - margins.bottom_mm
    if usable_width_mm <= 0 or usable_height_mm <= 0 or gap_mm < 2:
        errors.append("إعدادات الورقة والهوامش والفاصل غير صالحة.")
    for card_type in sorted(card_sizes):
        width_mm, height_mm = card_sizes[card_type]
        if width_mm <= 0 or height_mm <= 0:
            continue
        request = ImpositionRequest(
            sheet_width_mm=sheet_width_mm,
            sheet_height_mm=sheet_height_mm,
            items=[
                Item(
                    design_id=1,
                    width_mm=width_mm,
                    height_mm=height_mm,
                    quantity=1,
                )
            ],
            constraints=Constraints(margins_mm=margins, gap_mm=gap_mm),
        )
        try:
            impose(request)
        except ImpossibleLayout:
            errors.append(
                f"مقاس {card_type_label(card_type)} لا يناسب الورقة الحالية "
                "مع الهوامش والفاصل المحددة."
            )
    if errors:
        raise SettingsValidationError(errors)


def validate_service_layout(
    *,
    sheet_width_mm: int,
    sheet_height_mm: int,
    service_margin_mm: int,
    service_gap_mm: int,
) -> None:
    margins = Margins(
        top_mm=service_margin_mm,
        right_mm=service_margin_mm,
        bottom_mm=service_margin_mm,
        left_mm=service_margin_mm,
    )
    request = ImpositionRequest(
        sheet_width_mm=sheet_width_mm,
        sheet_height_mm=sheet_height_mm,
        items=[
            Item(
                design_id=1,
                width_mm=10,
                height_mm=10,
                quantity=1,
                rotation_allowed=False,
            )
        ],
        constraints=Constraints(margins_mm=margins, gap_mm=service_gap_mm),
    )
    try:
        impose(request)
    except ImpossibleLayout as exc:
        raise SettingsValidationError(
            ["هامش الخدمات أو فاصل الخدمات لا يناسب الورقة الحالية."]
        ) from exc


def compute_price_example(
    *,
    rule: PriceRuleDraft,
    paper_price_piasters: int,
    sheet_count: int,
) -> PriceQuote:
    if paper_price_piasters < 0:
        raise SettingsValidationError(["سعر الورق يجب أن يكون رقماً غير سالب بالجنيه."])
    if sheet_count <= 0:
        raise SettingsValidationError(["عدد الأوراق يجب أن يكون أكبر من صفر."])
    return price_order(
        _PriceFacts(design_fee_piasters=0),
        rule,
        paper_price_piasters,
        sheet_count,
    )


def preview_cards_per_sheet(
    *,
    width_mm: int,
    height_mm: int,
    sheet_width_mm: int,
    sheet_height_mm: int,
    margins: Margins,
    gap_mm: int,
) -> int:
    request = ImpositionRequest(
        sheet_width_mm=sheet_width_mm,
        sheet_height_mm=sheet_height_mm,
        items=[
            Item(
                design_id=1,
                width_mm=width_mm,
                height_mm=height_mm,
                quantity=1,
            )
        ],
        constraints=Constraints(margins_mm=margins, gap_mm=gap_mm),
    )
    try:
        result = impose(request)
    except ImpossibleLayout as exc:
        raise SettingsValidationError(
            ["المقاس لا يناسب الورقة الحالية مع الهوامش والفاصل المحددة."]
        ) from exc
    return int(result.per_sheet_capacity[1])


def changed_fields(
    old_values: Mapping[str, object],
    new_values: Mapping[str, object],
) -> list[FieldChange]:
    changes: list[FieldChange] = []
    for field_key in new_values:
        old_value = old_values.get(field_key)
        new_value = new_values[field_key]
        if old_value == new_value:
            continue
        old_text = "" if old_value is None else str(old_value)
        new_text = "" if new_value is None else str(new_value)
        changes.append(FieldChange(field_key, old_text, new_text))
    return changes


def format_card_size_cm(value_mm: int) -> str:
    return format_cm_from_mm(value_mm)


def validate_card_size_cm_fields(width_raw: str, height_raw: str) -> tuple[int, int]:
    errors: list[str] = []
    width_mm = _parse_cm(width_raw, "العرض", errors)
    height_mm = _parse_cm(height_raw, "الارتفاع", errors)
    if errors:
        raise SettingsValidationError(errors)
    assert width_mm is not None
    assert height_mm is not None
    return width_mm, height_mm


def active_value_label(is_active: bool) -> str:
    return "مفعل" if is_active else "معطل"


def paper_log_values(
    *,
    name: str,
    price_per_sheet_piasters: int,
    stock_sheets: int | None,
    low_stock_threshold_sheets: int,
    is_active: bool,
) -> dict[str, str]:
    return {
        "name": name,
        "price_per_sheet_piasters": format_piasters(price_per_sheet_piasters),
        "stock_sheets": "" if stock_sheets is None else str(stock_sheets),
        "low_stock_threshold_sheets": str(low_stock_threshold_sheets),
        "is_active": active_value_label(is_active),
    }


def paper_draft_log_values(draft: PaperDraft) -> dict[str, str]:
    return paper_log_values(
        name=draft.name,
        price_per_sheet_piasters=draft.price_per_sheet_piasters,
        stock_sheets=draft.stock_sheets,
        low_stock_threshold_sheets=draft.low_stock_threshold_sheets,
        is_active=draft.is_active,
    )


def price_rule_log_values(
    *,
    margin_percent: int,
    rounding_step_piasters: int,
    minimum_price_piasters: int,
    deposit_percent: int,
) -> dict[str, str]:
    return {
        "margin_percent": str(margin_percent),
        "rounding_step_piasters": format_piasters(rounding_step_piasters),
        "minimum_price_piasters": format_piasters(minimum_price_piasters),
        "deposit_percent": str(deposit_percent),
    }


def price_rule_draft_log_values(draft: PriceRuleDraft) -> dict[str, str]:
    return price_rule_log_values(
        margin_percent=draft.margin_percent,
        rounding_step_piasters=draft.rounding_step_piasters,
        minimum_price_piasters=draft.minimum_price_piasters,
        deposit_percent=draft.deposit_percent,
    )


def shop_settings_log_values(
    *,
    shop_name: str,
    shop_phone: str,
    shop_address: str,
    sheet_width_mm: int,
    sheet_height_mm: int,
    margin_top_mm: int,
    margin_right_mm: int,
    margin_bottom_mm: int,
    margin_left_mm: int,
    gap_mm: int,
    service_margin_mm: int,
    service_gap_mm: int,
    max_copies: int,
    max_images: int,
    max_sheets: int,
    max_quantity_cards: int,
) -> dict[str, str]:
    return {
        "shop_name": shop_name,
        "shop_phone": shop_phone,
        "shop_address": shop_address,
        "sheet_width_mm": str(sheet_width_mm),
        "sheet_height_mm": str(sheet_height_mm),
        "margin_top_mm": str(margin_top_mm),
        "margin_right_mm": str(margin_right_mm),
        "margin_bottom_mm": str(margin_bottom_mm),
        "margin_left_mm": str(margin_left_mm),
        "gap_mm": str(gap_mm),
        "service_margin_mm": str(service_margin_mm),
        "service_gap_mm": str(service_gap_mm),
        "max_copies": str(max_copies),
        "max_images": str(max_images),
        "max_sheets": str(max_sheets),
        "max_quantity_cards": str(max_quantity_cards),
    }


def shop_settings_draft_log_values(draft: ShopSettingsDraft) -> dict[str, str]:
    return shop_settings_log_values(
        shop_name=draft.shop_name,
        shop_phone=draft.shop_phone,
        shop_address=draft.shop_address,
        sheet_width_mm=draft.sheet_width_mm,
        sheet_height_mm=draft.sheet_height_mm,
        margin_top_mm=draft.margin_top_mm,
        margin_right_mm=draft.margin_right_mm,
        margin_bottom_mm=draft.margin_bottom_mm,
        margin_left_mm=draft.margin_left_mm,
        gap_mm=draft.gap_mm,
        service_margin_mm=draft.service_margin_mm,
        service_gap_mm=draft.service_gap_mm,
        max_copies=draft.max_copies,
        max_images=draft.max_images,
        max_sheets=draft.max_sheets,
        max_quantity_cards=draft.max_quantity_cards,
    )


def card_size_log_values(
    card_type: str,
    width_mm: int,
    height_mm: int,
) -> dict[str, str]:
    return {
        f"width_mm_{card_type}": format_cm_from_mm(width_mm),
        f"height_mm_{card_type}": format_cm_from_mm(height_mm),
    }


def paper_stock_warning(
    *,
    name: str,
    stock_sheets: int | None,
    low_stock_threshold_sheets: int,
) -> str:
    if stock_sheets is None:
        return ""
    if stock_sheets <= low_stock_threshold_sheets:
        return f"تنبيه: مخزون {name} منخفض. المتبقي {stock_sheets} ورقة."
    return ""


_SECTION_LABELS: dict[str, str] = {
    "papers": "الورق والخامات",
    "card_sizes": "مقاسات الأقسام",
    "price_rule": "قاعدة السعر",
    "shop": "إعدادات المطبعة",
    "templates": "القوالب",
}

_FIELD_LABELS: dict[str, str] = {
    "name": "الاسم",
    "price_per_sheet_piasters": "سعر الورق",
    "stock_sheets": "المخزون",
    "low_stock_threshold_sheets": "حد تنبيه المخزون",
    "is_active": "الحالة",
    "margin_percent": "نسبة الربح",
    "rounding_step_piasters": "خطوة التقريب",
    "minimum_price_piasters": "أقل سعر",
    "deposit_percent": "نسبة العربون",
    "shop_name": "اسم المطبعة",
    "shop_phone": "هاتف المطبعة",
    "shop_address": "عنوان المطبعة",
    "sheet_width_mm": "عرض الورقة",
    "sheet_height_mm": "ارتفاع الورقة",
    "margin_top_mm": "الهامش العلوي",
    "margin_right_mm": "الهامش الأيمن",
    "margin_bottom_mm": "الهامش السفلي",
    "margin_left_mm": "الهامش الأيسر",
    "gap_mm": "فاصل الكروت",
    "service_margin_mm": "هامش الخدمات",
    "service_gap_mm": "فاصل الخدمات",
    "max_copies": "الحد الأقصى للنسخ",
    "max_images": "الحد الأقصى للصور",
    "max_sheets": "الحد الأقصى للأوراق",
    "max_quantity_cards": "الحد الأقصى لكمية الكروت",
}


def setting_section_label(section: str) -> str:
    return _SECTION_LABELS.get(section, section)


def setting_field_label(field_key: str) -> str:
    if field_key.startswith("width_mm_"):
        card_type = field_key.removeprefix("width_mm_")
        return f"العرض — {card_type_label(card_type)}"
    if field_key.startswith("height_mm_"):
        card_type = field_key.removeprefix("height_mm_")
        return f"الارتفاع — {card_type_label(card_type)}"
    return _FIELD_LABELS.get(field_key, field_key)
