from collections.abc import Iterator
from pathlib import Path
from typing import cast

import fitz
import pytest
from django.core.management import call_command
from django.test import override_settings
from django.test.utils import setup_databases, teardown_databases
from django.utils import timezone

from shop.adapters.db.models import (
    CardSize,
    Customer,
    Design,
    Order,
    PaperType,
    PriceRule,
    SheetSize,
    ShopSettings,
    Template,
)
from shop.adapters.render.design_pdf import render_design_file
from shop.application.use_cases import (
    attach_design,
    create_order,
    price_order_now,
    run_imposition,
)
from shop.composition import deactivate_current_runs, get_current_run, run_factory
from shop.domain.imposition import (
    Constraints,
    ImpositionRequest,
    Item,
    Margins,
    impose,
)


@pytest.fixture(autouse=True)
def _django_database() -> Iterator[None]:
    old_config = setup_databases(verbosity=0, interactive=False)
    try:
        yield
    finally:
        teardown_databases(old_config, verbosity=0)


def test_seed_demo_creates_owner_sample_data_and_is_idempotent(tmp_path: Path) -> None:
    files_dir = tmp_path / "shop_data"
    with override_settings(SHOP_FILES_DIR=files_dir):
        call_command("seed_demo")

        expected_sizes = {
            "wedding": (100, 70),
            "funeral": (148, 210),
            "personal_card": (90, 50),
            "doctor_prescription": (148, 210),
            "visiting_card": (90, 50),
            "sebua": (90, 50),
            "teacher_notes": (105, 148),
        }
        assert CardSize.objects.count() == 7
        for card_type, (width_mm, height_mm) in expected_sizes.items():
            size = CardSize.objects.get(card_type=card_type, is_active=True)
            assert (size.width_mm, size.height_mm) == (width_mm, height_mm)

        expected_papers = {
            "ورق عادي": 200,
            "كوشية رفيع": 500,
            "كوشية سميك": 800,
            "استيكر": 1200,
        }
        assert PaperType.objects.count() == 4
        for name, price in expected_papers.items():
            paper = PaperType.objects.get(name=name, is_active=True)
            assert paper.price_per_sheet_piasters == price

        rule = PriceRule.objects.get(is_active=True)
        assert rule.margin_percent == 200
        assert rule.rounding_step_piasters == 500
        assert rule.minimum_price_piasters == 10000
        assert rule.deposit_percent == 50

        sheet = SheetSize.objects.get(is_active=True)
        assert (sheet.width_mm, sheet.height_mm) == (480, 330)

        settings_row = ShopSettings.objects.get(pk=1)
        assert settings_row.gap_mm == 3
        assert settings_row.margins == {
            "top_mm": 6,
            "right_mm": 6,
            "bottom_mm": 6,
            "left_mm": 6,
        }
        assert settings_row.default_price_rule_id == rule.pk

        template = cast(Template, Template.objects.get(card_type="visiting_card"))
        design_path = Path(template.design_file)
        assert design_path.is_file()
        document = fitz.open(str(design_path))
        try:
            text = "".join(page.get_text() for page in document)
        finally:
            document.close()
        assert "01000000000" in text

        counts_before = (
            CardSize.objects.count(),
            PaperType.objects.count(),
            PriceRule.objects.count(),
            SheetSize.objects.count(),
            Template.objects.count(),
        )
        call_command("seed_demo")
        assert (
            CardSize.objects.count(),
            PaperType.objects.count(),
            PriceRule.objects.count(),
            SheetSize.objects.count(),
            Template.objects.count(),
        ) == counts_before


def test_seeded_90x50_card_fits_30_on_480x330_sheet() -> None:
    with override_settings(SHOP_FILES_DIR=Path("/tmp/printly-seed-test")):
        call_command("seed_demo")
    sheet = SheetSize.objects.get(is_active=True)
    card = CardSize.objects.get(card_type="visiting_card", is_active=True)
    settings_row = ShopSettings.objects.get(pk=1)
    margins = settings_row.margins
    result = impose(
        ImpositionRequest(
            sheet_width_mm=sheet.width_mm,
            sheet_height_mm=sheet.height_mm,
            items=[
                Item(
                    design_id=1,
                    width_mm=card.width_mm,
                    height_mm=card.height_mm,
                    quantity=30,
                )
            ],
            constraints=Constraints(
                margins_mm=Margins(
                    top_mm=margins["top_mm"],
                    right_mm=margins["right_mm"],
                    bottom_mm=margins["bottom_mm"],
                    left_mm=margins["left_mm"],
                ),
                gap_mm=settings_row.gap_mm,
            ),
        )
    )
    assert result.per_sheet_capacity[1] == 30
    assert result.sheet_count == 1


def test_order_deposit_can_be_overridden_to_zero(tmp_path: Path) -> None:
    files_dir = tmp_path / "shop_data"
    with override_settings(SHOP_FILES_DIR=files_dir):
        call_command("seed_demo")
        template = Template.objects.get(card_type="visiting_card")
        customer = Customer.objects.create(name="Test Customer", phone="01000000000")
        paper = PaperType.objects.get(name="ورق عادي")
        rule = PriceRule.objects.get(is_active=True)
        order_record = create_order(
            Order.objects.create,
            customer=customer,
            card_type="visiting_card",
            quantity_cards=1,
            paper_type=paper,
            deposit_percent_override=0,
        )
        order = Order.objects.get(pk=order_record.pk)
        assert order.deposit_percent_override == 0
        design_file = tmp_path / "design.pdf"
        render_design_file(
            template_file=str(template.design_file),
            card_data={"name": "Test Customer"},
            width_mm=90,
            height_mm=50,
            out_path=design_file,
        )
        design_record = attach_design(
            order,
            Design.objects.create,
            file=str(design_file),
            width_mm=90,
            height_mm=50,
        )
        design = Design.objects.get(pk=design_record.pk)
        run_imposition(
            order,
            design=design,
            sheet_size=SheetSize.objects.get(is_active=True),
            settings=ShopSettings.objects.get(pk=1),
            deactivate_current_runs=deactivate_current_runs,
            create_run=run_factory,
        )
        quote = price_order_now(
            order,
            rule=rule,
            paper_price_piasters=paper.price_per_sheet_piasters,
            get_current_run=get_current_run,
            priced_at=timezone.now(),
        )
        order.refresh_from_db()
        assert quote.total_piasters == 10000
        assert quote.deposit_piasters == 0
        assert order.deposit_required_piasters == 0
        assert order.price_rule_id == rule.pk
