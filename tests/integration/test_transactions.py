from collections.abc import Iterator
from pathlib import Path

import pytest
from django.core.management import call_command
from django.db import transaction
from django.test import override_settings
from django.test.utils import setup_databases, teardown_databases

from shop.adapters.db.models import (
    Customer,
    Design,
    ImpositionRun,
    Order,
    PaperType,
    SheetSize,
    ShopSettings,
)
from shop.application.use_cases import attach_design, create_order, run_imposition


@pytest.fixture(autouse=True)
def _django_database() -> Iterator[None]:
    old_config = setup_databases(verbosity=0, interactive=False)
    try:
        yield
    finally:
        teardown_databases(old_config, verbosity=0)


def test_run_imposition_failure_rolls_back_deactivation(tmp_path: Path) -> None:
    with override_settings(SHOP_FILES_DIR=tmp_path / "shop_data"):
        call_command("seed_demo")
    customer = Customer.objects.create(name="Test Customer", phone="01000000000")
    paper = PaperType.objects.get(name="ورق عادي")
    order_record = create_order(
        Order.objects.create,
        customer=customer,
        card_type="visiting_card",
        quantity_cards=1,
        paper_type=paper,
    )
    order = Order.objects.get(pk=order_record.pk)
    design_record = attach_design(
        order,
        Design.objects.create,
        file=str(tmp_path / "design.pdf"),
        width_mm=90,
        height_mm=50,
    )
    design = Design.objects.get(pk=design_record.pk)
    existing_run = ImpositionRun.objects.create(
        order=order,
        request_json={"items": []},
        result_json={},
        sheet_count=1,
        is_current=True,
        algorithm_version="grid-v1",
    )
    order_snapshot = {
        field: getattr(order, field)
        for field in (
            "status",
            "total_piasters",
            "deposit_required_piasters",
            "sheet_count",
            "priced_at",
            "updated_at",
        )
    }
    runs_before = list(
        ImpositionRun.objects.filter(order=order).values_list(
            "pk", "is_current", "sheet_count", "algorithm_version"
        )
    )

    def fail_create_run(**kwargs: object) -> ImpositionRun:
        del kwargs
        raise RuntimeError("forced failure after deactivation")

    with pytest.raises(RuntimeError, match="forced failure"):
        run_imposition(
            order,
            design=design,
            sheet_size=SheetSize.objects.get(is_active=True),
            settings=ShopSettings.objects.get(pk=1),
            deactivate_current_runs=lambda o: ImpositionRun.objects.filter(
                order=o, is_current=True
            ).update(is_current=False),
            create_run=fail_create_run,
            atomic=transaction.atomic,
        )

    existing_run.refresh_from_db()
    order.refresh_from_db()
    assert existing_run.is_current is True
    assert list(
        ImpositionRun.objects.filter(order=order).values_list(
            "pk", "is_current", "sheet_count", "algorithm_version"
        )
    ) == runs_before
    assert {
        field: getattr(order, field)
        for field in (
            "status",
            "total_piasters",
            "deposit_required_piasters",
            "sheet_count",
            "priced_at",
            "updated_at",
        )
    } == order_snapshot
