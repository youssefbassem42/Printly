"""Seed the shop PC or demo install with the owner-supplied sample data."""

from __future__ import annotations

from pathlib import Path
from typing import cast

from django.conf import settings
from django.core.management.base import BaseCommand

from shop.adapters.db.models import (
    CardSize,
    CardType,
    PaperType,
    PriceRule,
    SheetSize,
    ShopSettings,
    Template,
    TemplateField,
)
from shop.adapters.render.design_pdf import render_design_file

CARD_SIZES_MM: tuple[tuple[str, int, int], ...] = (
    (str(CardType.WEDDING), 100, 70),
    (str(CardType.FUNERAL), 148, 210),
    (str(CardType.PERSONAL_CARD), 90, 50),
    (str(CardType.DOCTOR_PRESCRIPTION), 148, 210),
    (str(CardType.VISITING_CARD), 90, 50),
    (str(CardType.SEBUA), 90, 50),
    (str(CardType.TEACHER_NOTES), 105, 148),
)

PAPER_TYPES: tuple[tuple[str, int], ...] = (
    ("ورق عادي", 200),
    ("كوشية رفيع", 500),
    ("كوشية سميك", 800),
    ("استيكر", 1200),
)

DEFAULT_MARGINS_MM: dict[str, int] = {
    "top_mm": 6,
    "right_mm": 6,
    "bottom_mm": 6,
    "left_mm": 6,
}

SHEET_SIZE_MM: tuple[int, int] = (480, 330)
PRICE_RULE_VALUES: dict[str, int] = {
    "margin_percent": 200,
    "rounding_step_piasters": 500,
    "minimum_price_piasters": 10000,
    "deposit_percent": 50,
}
SAMPLE_TEMPLATE_NAME = "قالب كارت زيارة"
SAMPLE_CARD_DATA: dict[str, str] = {
    "name": "محمد أحمد",
    "title": "مهندس برمجيات",
    "phone": "01000000000",
    "address": "أسيوط",
}


def _seed_card_sizes() -> None:
    for card_type, width_mm, height_mm in CARD_SIZES_MM:
        card_size = CardSize.objects.filter(card_type=card_type).order_by("pk").first()
        if card_size is None:
            CardSize.objects.create(
                card_type=card_type,
                width_mm=width_mm,
                height_mm=height_mm,
                is_active=True,
            )
            continue
        card_size.width_mm = width_mm
        card_size.height_mm = height_mm
        card_size.is_active = True
        card_size.save(update_fields=["width_mm", "height_mm", "is_active", "updated_at"])


def _seed_paper_types() -> None:
    for name, price_piasters in PAPER_TYPES:
        paper = PaperType.objects.filter(name=name).order_by("pk").first()
        if paper is None:
            PaperType.objects.create(
                name=name,
                price_per_sheet_piasters=price_piasters,
                is_active=True,
            )
            continue
        paper.price_per_sheet_piasters = price_piasters
        paper.is_active = True
        paper.save(
            update_fields=["price_per_sheet_piasters", "is_active", "updated_at"]
        )


def _seed_sheet_size() -> None:
    width_mm, height_mm = SHEET_SIZE_MM
    sheet = (
        SheetSize.objects.filter(width_mm=width_mm, height_mm=height_mm)
        .order_by("pk")
        .first()
    )
    if sheet is None:
        SheetSize.objects.create(width_mm=width_mm, height_mm=height_mm, is_active=True)
        return
    sheet.is_active = True
    sheet.save(update_fields=["is_active", "updated_at"])


def _seed_price_rule() -> PriceRule:
    rule = cast(
        PriceRule | None,
        PriceRule.objects.filter(is_active=True, **PRICE_RULE_VALUES)
        .order_by("pk")
        .first(),
    )
    if rule is not None:
        return rule
    return cast(PriceRule, PriceRule.objects.create(is_active=True, **PRICE_RULE_VALUES))


def _seed_template() -> Template:
    design_path = (
        Path(str(settings.SHOP_FILES_DIR)) / "templates" / "visiting-card-sample.pdf"
    )
    render_design_file(
        template_file="",
        card_data=dict(SAMPLE_CARD_DATA),
        width_mm=90,
        height_mm=50,
        out_path=design_path,
    )
    template = cast(
        Template | None,
        Template.objects.filter(
            card_type=str(CardType.VISITING_CARD), name=SAMPLE_TEMPLATE_NAME
        )
        .order_by("pk")
        .first(),
    )
    if template is None:
        template = cast(
            Template,
            Template.objects.create(
                card_type=str(CardType.VISITING_CARD),
                name=SAMPLE_TEMPLATE_NAME,
                design_file=str(design_path),
                is_active=True,
            ),
        )
    template.design_file = str(design_path)
    template.is_active = True
    template.save(update_fields=["design_file", "is_active", "updated_at"])

    # Seed default fields for the visiting-card template.
    default_fields = [
        ("name", "الاسم", "text", True, None, None, 18, "right", "", ""),
        ("date", "التاريخ", "date", True, None, None, 18, "right", "", ""),
        ("phone", "الهاتف", "phone", True, None, None, 18, "right", "", ""),
    ]
    for (
        fname,
        label,
        ftype,
        required,
        px,
        py,
        fsize,
        align,
        phrase,
        religion,
    ) in default_fields:
        TemplateField.objects.update_or_create(
            template=template,
            name=fname,
            defaults={
                "label": label,
                "field_type": ftype,
                "required": required,
                "position_x_mm": px,
                "position_y_mm": py,
                "font_size_pt": fsize,
                "alignment": align,
                "phrase_text": phrase,
                "religion_value": religion,
            },
        )
    return template


class Command(BaseCommand):  # type: ignore[misc]
    help = "Create the seeded shop settings, card sizes, papers, price rule, and template."

    def handle(self, *args: object, **options: object) -> None:
        del args, options
        _seed_sheet_size()
        _seed_card_sizes()
        _seed_paper_types()
        price_rule = _seed_price_rule()
        template = _seed_template()
        ShopSettings.objects.update_or_create(
            pk=1,
            defaults={
                "gap_mm": 3,
                "margins": dict(DEFAULT_MARGINS_MM),
                "default_price_rule": price_rule,
            },
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"demo data ready: {len(CARD_SIZES_MM)} card types, "
                f"{len(PAPER_TYPES)} paper types, template {template.pk}"
            )
        )
