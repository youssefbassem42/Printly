from collections.abc import Iterator
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import transaction
from django.test import Client
from django.test.utils import (
    setup_databases,
    setup_test_environment,
    teardown_databases,
    teardown_test_environment,
)
from django.urls import reverse

from shop.adapters.db.models import (
    CardSize,
    CardType,
    PaperType,
    PriceRule,
    SheetSize,
    ShopSettings,
)


@pytest.fixture(scope="session", autouse=True)
def _django_database() -> Iterator[None]:
    setup_test_environment()
    old_config = setup_databases(verbosity=0, interactive=False)
    try:
        yield
    finally:
        teardown_databases(old_config, verbosity=0)
        teardown_test_environment()


@pytest.fixture(autouse=True)
def _isolate_test(tmp_path: Path) -> Iterator[None]:
    original_files_dir = settings.SHOP_FILES_DIR
    settings.SHOP_FILES_DIR = tmp_path / "shop_data"
    with transaction.atomic():
        try:
            yield
        finally:
            transaction.set_rollback(True)
    settings.SHOP_FILES_DIR = original_files_dir


@pytest.fixture
def client() -> Client:
    return Client()


@pytest.fixture
def shop_data() -> dict[str, object]:
    shop_settings = ShopSettings.objects.get(pk=1)
    price_rule = PriceRule.objects.create(
        margin_percent=40,
        rounding_step_piasters=500,
        minimum_price_piasters=0,
        deposit_percent=50,
    )
    shop_settings.gap_mm = 3
    shop_settings.margins = {"top_mm": 6, "right_mm": 6, "bottom_mm": 6, "left_mm": 6}
    shop_settings.default_price_rule = price_rule
    shop_settings.save(update_fields=["gap_mm", "margins", "default_price_rule", "updated_at"])
    CardSize.objects.create(
        card_type=CardType.WEDDING,
        width_mm=90,
        height_mm=200,
        is_active=True,
    )
    SheetSize.objects.create(width_mm=480, height_mm=330, is_active=True)
    thick_paper = PaperType.objects.create(
        name="ورق سميك",
        price_per_sheet_piasters=1500,
        is_active=True,
    )
    normal_paper = PaperType.objects.create(
        name="ورق عادي",
        price_per_sheet_piasters=1000,
        is_active=True,
    )
    return {
        "price_rule": price_rule,
        "thick_paper": thick_paper,
        "normal_paper": normal_paper,
    }


@pytest.fixture
def operator_client(client: Client, monkeypatch: pytest.MonkeyPatch) -> Client:
    monkeypatch.setattr(
        "shop.management.commands.create_operator.getpass",
        lambda prompt="": "shop-pass-123",
    )
    call_command("create_operator", username="operator")
    response = client.post(
        reverse("shop:login"),
        {"username": "operator", "password": "shop-pass-123"},
    )
    assert response.status_code == 302
    assert response.url == reverse("shop:new_order")
    return client


@pytest.fixture
def owner_client() -> Client:
    owner = get_user_model().objects.create_user(
        username="owner",
        password="owner-pass-123",
        is_staff=True,
    )
    django_client = Client()
    django_client.force_login(owner)
    return django_client
