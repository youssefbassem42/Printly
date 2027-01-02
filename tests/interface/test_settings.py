from pathlib import Path
from typing import cast

import fitz
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from shop import composition
from shop.adapters.db.models import (
    Approval,
    CardSize,
    Order,
    PaperType,
    PriceRule,
    ServiceRun,
    SettingChange,
    ShopSettings,
    Template,
)
from shop.application import use_cases
from shop.application.formatting import format_piasters


def _paper_update_payload(paper: PaperType, **overrides: str) -> dict[str, str]:
    payload = {
        "section": "papers",
        "action": "update",
        "paper_id": str(paper.pk),
        "name": str(paper.name),
        "price_pounds": format_piasters(int(paper.price_per_sheet_piasters)),
        "stock_sheets": "" if paper.stock_sheets is None else str(paper.stock_sheets),
        "low_stock_threshold_sheets": str(paper.low_stock_threshold_sheets),
        "is_active": "true" if paper.is_active else "false",
    }
    payload.update(overrides)
    return payload


def _shop_payload(settings_row: ShopSettings, **overrides: str) -> dict[str, str]:
    sheet_size = composition.active_sheet_size()
    margins = settings_row.margins or {}
    payload = {
        "section": "shop",
        "shop_name": str(settings_row.shop_name),
        "shop_phone": str(settings_row.shop_phone),
        "shop_address": str(settings_row.shop_address),
        "sheet_width_mm": str(sheet_size.width_mm) if sheet_size is not None else "480",
        "sheet_height_mm": str(sheet_size.height_mm) if sheet_size is not None else "330",
        "margin_top_mm": str(margins.get("top_mm", 6)),
        "margin_right_mm": str(margins.get("right_mm", 6)),
        "margin_bottom_mm": str(margins.get("bottom_mm", 6)),
        "margin_left_mm": str(margins.get("left_mm", 6)),
        "gap_mm": str(settings_row.gap_mm),
        "service_margin_mm": str(settings_row.service_margin_mm),
        "service_gap_mm": str(settings_row.service_gap_mm),
        "max_copies": str(settings_row.max_copies),
        "max_images": str(settings_row.max_images),
        "max_sheets": str(settings_row.max_sheets),
        "max_quantity_cards": str(settings_row.max_quantity_cards),
    }
    payload.update(overrides)
    return payload


def _price_rule_payload(rule: PriceRule, **overrides: str) -> dict[str, str]:
    payload = {
        "section": "price_rule",
        "margin_percent": str(rule.margin_percent),
        "rounding_step_pounds": format_piasters(int(rule.rounding_step_piasters)),
        "minimum_price_pounds": format_piasters(int(rule.minimum_price_piasters)),
        "deposit_percent": str(rule.deposit_percent),
    }
    payload.update(overrides)
    return payload


def _walk_to_priced_order(
    client: Client,
    shop_data: dict[str, object],
    *,
    quantity_cards: int = 13,
    paper_key: str = "thick_paper",
) -> Order:
    paper = shop_data[paper_key]
    assert isinstance(paper, PaperType)
    response = client.post(reverse("shop:new_order"), {"card_type": "wedding"})
    assert response.status_code == 302
    response = client.post(
        reverse("shop:customer"),
        {"name": "Test Customer", "phone": "01000000000"},
    )
    assert response.status_code == 302
    response = client.post(
        reverse("shop:card_data"),
        {"name": "Test Customer", "date": "2026-12-29", "phone": "01000000000"},
    )
    assert response.status_code == 302
    response = client.post(reverse("shop:confirm"), {})
    assert response.status_code == 302
    response = client.post(
        reverse("shop:quantity_paper"),
        {"quantity_cards": str(quantity_cards), "paper_type_id": str(paper.pk)},
    )
    assert response.status_code == 302
    order = Order.objects.order_by("-pk").first()
    assert order is not None
    return cast(Order, order)


def _walk_to_preview(
    client: Client,
    shop_data: dict[str, object],
    *,
    quantity_cards: int = 13,
    paper_key: str = "thick_paper",
) -> Order:
    order = _walk_to_priced_order(
        client,
        shop_data,
        quantity_cards=quantity_cards,
        paper_key=paper_key,
    )
    response = client.post(reverse("shop:start_preview", args=[order.pk]), {})
    assert response.status_code == 302
    order.refresh_from_db()
    assert order.status == "preview"
    return order


def _make_image(tmp_path: Path, name: str, width_px: int = 800, height_px: int = 1200) -> Path:
    image_path = tmp_path / name
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, width_px, height_px), False)
    pixmap.save(str(image_path))
    return image_path


def _uploaded_image(path: Path) -> SimpleUploadedFile:
    return SimpleUploadedFile(path.name, path.read_bytes(), content_type="image/png")


# --- Access control ----------------------------------------------------------


def test_settings_page_is_owner_only_and_linked_only_for_owner(
    operator_client: Client,
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    anonymous = Client()
    response = anonymous.get(reverse("shop:settings"))
    assert response.status_code == 302
    assert reverse("shop:login") in response.url

    response = operator_client.get(reverse("shop:settings"))
    assert response.status_code == 403
    response = operator_client.post(
        reverse("shop:settings"),
        {"section": "templates", "template_id": "1", "is_active": "true"},
    )
    assert response.status_code == 403
    response = operator_client.get(reverse("shop:new_order"))
    assert response.status_code == 200
    assert reverse("shop:settings") not in response.content.decode("utf-8")

    response = owner_client.get(reverse("shop:new_order"))
    assert response.status_code == 200
    assert f'href="{reverse("shop:settings")}"' in response.content.decode("utf-8")
    response = owner_client.get(reverse("shop:settings"))
    assert response.status_code == 200


def test_settings_page_is_arabic_rtl_with_five_sections(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    response = owner_client.get(reverse("shop:settings"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert '<html dir="rtl" lang="ar">' in html
    for heading in (
        "الورق والخامات",
        "مقاسات الأقسام",
        "قاعدة السعر",
        "إعدادات المطبعة",
        "القوالب",
    ):
        assert heading in html
    for untranslated in ("Settings", "Save", "Cancel", "Required", "Invalid"):
        assert untranslated not in html


# --- Owner changes propagate -------------------------------------------------


def test_paper_price_change_propagates_to_new_prices_and_keeps_old_orders(
    operator_client: Client,
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    old_order = _walk_to_priced_order(operator_client, shop_data)
    assert old_order.total_piasters == 6500

    response = owner_client.post(
        reverse("shop:settings"),
        _paper_update_payload(paper, price_pounds="20.00"),
    )
    assert response.status_code == 302
    paper.refresh_from_db()
    assert paper.price_per_sheet_piasters == 2000

    old_order.refresh_from_db()
    assert old_order.total_piasters == 6500
    assert old_order.paper_price_snapshot == 1500
    response = operator_client.get(reverse("shop:price", args=[old_order.pk]))
    assert response.status_code == 200
    assert "65.00" in response.content.decode("utf-8")

    new_order = _walk_to_priced_order(operator_client, shop_data)
    assert new_order.total_piasters == 8500
    assert new_order.paper_price_snapshot == 2000
    response = operator_client.get(reverse("shop:price", args=[new_order.pk]))
    assert response.status_code == 200
    assert "85.00" in response.content.decode("utf-8")


def test_price_rule_change_creates_new_rule_and_keeps_old_order_history(
    operator_client: Client,
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    old_rule = shop_data["price_rule"]
    assert isinstance(old_rule, PriceRule)
    old_order = _walk_to_priced_order(operator_client, shop_data)
    assert old_order.price_rule_id == old_rule.pk
    old_total = old_order.total_piasters
    assert old_total == 6500

    response = owner_client.post(
        reverse("shop:settings"),
        _price_rule_payload(
            old_rule,
            margin_percent="100",
            rounding_step_pounds="10.00",
            minimum_price_pounds="0.00",
            deposit_percent="25",
        ),
    )
    assert response.status_code == 302
    old_rule.refresh_from_db()
    assert old_rule.is_active is False
    settings_row = composition.ensure_shop_settings()
    new_rule = composition.price_rule_for_settings(settings_row)
    assert new_rule is not None
    assert new_rule.pk != old_rule.pk
    assert new_rule.margin_percent == 100
    assert new_rule.rounding_step_piasters == 1000
    assert new_rule.minimum_price_piasters == 0
    assert new_rule.deposit_percent == 25

    changes = list(
        SettingChange.objects.filter(section="price_rule").order_by("changed_at", "pk")
    )
    assert [change.field_key for change in changes] == [
        "margin_percent",
        "rounding_step_piasters",
        "deposit_percent",
    ]
    assert changes[0].old_value == "40"
    assert changes[0].new_value == "100"
    assert changes[1].old_value == "5.00"
    assert changes[1].new_value == "10.00"
    assert changes[2].old_value == "50"
    assert changes[2].new_value == "25"

    old_order.refresh_from_db()
    assert old_order.total_piasters == old_total
    assert old_order.price_rule_id == old_rule.pk

    new_order = _walk_to_priced_order(operator_client, shop_data)
    assert new_order.price_rule_id == new_rule.pk
    assert new_order.total_piasters == 9000
    response = operator_client.get(reverse("shop:price", args=[new_order.pk]))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "90.00" in html
    assert "30.00" in html


def test_card_size_change_updates_new_imposition_and_keeps_old_order_size(
    operator_client: Client,
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    del paper
    old_order = _walk_to_priced_order(operator_client, shop_data)
    old_design = composition.latest_design(old_order)
    assert old_design is not None
    assert (old_design.width_mm, old_design.height_mm) == (90, 200)
    old_run = composition.get_current_run(old_order)
    assert old_run is not None
    old_result = old_run.result_json
    assert old_run.sheet_count == 3

    response = owner_client.post(
        reverse("shop:settings"),
        {
            "section": "card_sizes",
            "width_cm_wedding": "10",
            "height_cm_wedding": "15",
        },
    )
    assert response.status_code == 302
    card_size = CardSize.objects.get(card_type="wedding", is_active=True)
    assert (card_size.width_mm, card_size.height_mm) == (100, 150)

    old_order.refresh_from_db()
    old_design.refresh_from_db()
    old_run.refresh_from_db()
    assert (old_design.width_mm, old_design.height_mm) == (90, 200)
    assert old_run.sheet_count == 3
    assert old_run.result_json == old_result

    new_order = _walk_to_priced_order(operator_client, shop_data)
    new_design = composition.latest_design(new_order)
    assert new_design is not None
    assert (new_design.width_mm, new_design.height_mm) == (100, 150)
    new_run = composition.get_current_run(new_order)
    assert new_run is not None
    assert new_run.sheet_count == 2
    assert new_run.result_json["per_sheet_capacity"][str(new_design.pk)] == 9
    assert new_order.total_piasters == 4500


def test_price_rule_change_propagates_to_price_example_endpoint(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    response = owner_client.get(
        reverse("shop:settings_price_example"),
        {
            "margin_percent": "40",
            "rounding_step_pounds": "5.00",
            "minimum_price_pounds": "0.00",
            "deposit_percent": "50",
            "paper_price_pounds": "15.00",
            "sheet_count": "3",
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["paper_cost_display"] == "45.00"
    assert payload["total_display"] == "65.00"
    assert payload["deposit_display"] == "35.00"
    assert payload["balance_display"] == "30.00"

    response = owner_client.get(
        reverse("shop:settings_price_example"),
        {
            "margin_percent": "40",
            "rounding_step_pounds": "5.00",
            "minimum_price_pounds": "0.00",
            "deposit_percent": "101",
            "paper_price_pounds": "15.00",
            "sheet_count": "3",
        },
    )
    assert response.status_code == 400
    assert response.json()["ok"] is False
    assert "نسبة العربون" in response.json()["error"]


def test_cards_per_sheet_preview_uses_current_settings_and_handles_errors(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    response = owner_client.get(
        reverse("shop:settings_cards_per_sheet"),
        {"width_cm": "10", "height_cm": "15"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["cards_per_sheet"] == 9
    assert "9" in payload["message"]
    assert "عدد الكروت" in payload["message"]

    response = owner_client.get(
        reverse("shop:settings_cards_per_sheet"),
        {"width_cm": "50", "height_cm": "50"},
    )
    assert response.status_code == 400
    payload = response.json()
    assert payload["ok"] is False
    assert "لا يناسب" in payload["error"]

    response = owner_client.get(
        reverse("shop:settings_cards_per_sheet"),
        {"width_cm": "10.55", "height_cm": "15"},
    )
    assert response.status_code == 400
    assert "منزلة عشرية واحدة" in response.json()["error"]


# --- Validation and atomicity ------------------------------------------------


def test_invalid_paper_update_is_rejected_and_nothing_is_saved(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    response = owner_client.post(
        reverse("shop:settings"),
        _paper_update_payload(paper, price_pounds="-5"),
    )
    assert response.status_code == 400
    html = response.content.decode("utf-8")
    assert "سعر الورق" in html
    paper.refresh_from_db()
    assert paper.price_per_sheet_piasters == 1500
    assert SettingChange.objects.count() == 0

    response = owner_client.post(
        reverse("shop:settings"),
        _paper_update_payload(paper, name="ورق جديد", stock_sheets="abc"),
    )
    assert response.status_code == 400
    assert "المخزون" in response.content.decode("utf-8")
    paper.refresh_from_db()
    assert paper.name == "ورق سميك"
    assert paper.stock_sheets is None
    assert SettingChange.objects.count() == 0


def test_paper_add_and_deactivate_through_settings(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    response = owner_client.post(
        reverse("shop:settings"),
        {
            "section": "papers",
            "action": "create",
            "name": "ورق لامع",
            "price_pounds": "12.50",
            "stock_sheets": "20",
            "low_stock_threshold_sheets": "5",
            "is_active": "true",
        },
    )
    assert response.status_code == 302
    paper = PaperType.objects.get(name="ورق لامع")
    assert paper.price_per_sheet_piasters == 1250
    assert paper.stock_sheets == 20
    assert paper.low_stock_threshold_sheets == 5
    assert paper.is_active is True
    assert paper in composition.active_paper_types()
    assert SettingChange.objects.filter(
        section="papers",
        entity_id=paper.pk,
        field_key="name",
        new_value="ورق لامع",
    ).exists()

    response = owner_client.post(
        reverse("shop:settings"),
        _paper_update_payload(paper, is_active="false"),
    )
    assert response.status_code == 302
    paper.refresh_from_db()
    assert paper.is_active is False
    assert paper not in composition.active_paper_types()
    deactivation = SettingChange.objects.filter(
        entity_id=paper.pk,
        field_key="is_active",
        new_value="معطل",
    ).first()
    assert deactivation is not None
    assert deactivation.old_value == "مفعل"


def test_invalid_price_rule_is_rejected_without_creating_a_new_rule(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    old_rule = shop_data["price_rule"]
    assert isinstance(old_rule, PriceRule)
    rules_before = PriceRule.objects.count()
    response = owner_client.post(
        reverse("shop:settings"),
        _price_rule_payload(old_rule, margin_percent="55", deposit_percent="101"),
    )
    assert response.status_code == 400
    assert "نسبة العربون" in response.content.decode("utf-8")
    assert PriceRule.objects.count() == rules_before
    settings_row = composition.ensure_shop_settings()
    assert settings_row.default_price_rule_id == old_rule.pk
    old_rule.refresh_from_db()
    assert old_rule.is_active is True
    assert old_rule.margin_percent == 40
    assert SettingChange.objects.count() == 0


def test_invalid_card_sizes_rejected_atomically_with_arabic_field_error(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    card_size = CardSize.objects.get(card_type="wedding", is_active=True)
    response = owner_client.post(
        reverse("shop:settings"),
        {
            "section": "card_sizes",
            "width_cm_wedding": "10",
            "height_cm_wedding": "50",
        },
    )
    assert response.status_code == 400
    html = response.content.decode("utf-8")
    assert "أفراح" in html
    assert "لا يناسب" in html
    card_size.refresh_from_db()
    assert (card_size.width_mm, card_size.height_mm) == (90, 200)
    assert SettingChange.objects.count() == 0

    response = owner_client.post(
        reverse("shop:settings"),
        {
            "section": "card_sizes",
            "width_cm_wedding": "10.55",
            "height_cm_wedding": "15",
        },
    )
    assert response.status_code == 400
    assert "عرض أفراح" in response.content.decode("utf-8")
    card_size.refresh_from_db()
    assert (card_size.width_mm, card_size.height_mm) == (90, 200)
    assert SettingChange.objects.count() == 0


def test_card_size_accepts_one_decimal_centimetre_and_saves_millimetres(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    response = owner_client.post(
        reverse("shop:settings"),
        {
            "section": "card_sizes",
            "width_cm_wedding": "10.5",
            "height_cm_wedding": "15",
        },
    )
    assert response.status_code == 302
    card_size = CardSize.objects.get(card_type="wedding", is_active=True)
    assert (card_size.width_mm, card_size.height_mm) == (105, 150)
    changes = list(SettingChange.objects.filter(section="card_sizes"))
    assert {change.field_key for change in changes} <= {
        "width_mm_wedding",
        "height_mm_wedding",
    }
    response = owner_client.get(reverse("shop:settings"))
    assert 'value="10.5"' in response.content.decode("utf-8")


def test_shop_settings_validation_rejects_impossible_layout_and_bad_values(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    settings_row = composition.ensure_shop_settings()
    original = _shop_payload(settings_row)

    response = owner_client.post(
        reverse("shop:settings"),
        _shop_payload(settings_row, gap_mm="1"),
    )
    assert response.status_code == 400
    assert "الفاصل" in response.content.decode("utf-8")
    assert SettingChange.objects.count() == 0

    response = owner_client.post(
        reverse("shop:settings"),
        _shop_payload(settings_row, sheet_width_mm="200", sheet_height_mm="200"),
    )
    assert response.status_code == 400
    assert "لا يناسب" in response.content.decode("utf-8")
    settings_row.refresh_from_db()
    assert settings_row.gap_mm == 3
    sheet_size = composition.active_sheet_size()
    assert sheet_size is not None
    assert (sheet_size.width_mm, sheet_size.height_mm) == (480, 330)
    assert SettingChange.objects.count() == 0

    response = owner_client.post(
        reverse("shop:settings"),
        _shop_payload(settings_row, max_sheets="0"),
    )
    assert response.status_code == 400
    assert "الحد الأقصى للأوراق" in response.content.decode("utf-8")
    assert SettingChange.objects.count() == 0

    response = owner_client.post(
        reverse("shop:settings"),
        _shop_payload(
            settings_row,
            sheet_width_mm="300",
            sheet_height_mm="300",
            margin_top_mm="220",
        ),
    )
    assert response.status_code == 400
    assert "لا يناسب" in response.content.decode("utf-8")
    assert SettingChange.objects.count() == 0
    assert _shop_payload(composition.ensure_shop_settings()) == original


def test_shop_settings_update_applies_and_limits_propagate(
    operator_client: Client,
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del operator_client
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    settings_row = composition.ensure_shop_settings()
    response = owner_client.post(
        reverse("shop:settings"),
        _shop_payload(
            settings_row,
            shop_name="مطبعة الاختبار",
            shop_phone="01012345678",
            shop_address="القاهرة",
            gap_mm="2",
            max_copies="7",
            max_images="8",
            max_sheets="9",
            max_quantity_cards="10",
        ),
    )
    assert response.status_code == 302
    settings_row.refresh_from_db()
    assert settings_row.shop_name == "مطبعة الاختبار"
    assert settings_row.shop_phone == "01012345678"
    assert settings_row.shop_address == "القاهرة"
    assert settings_row.gap_mm == 2
    assert settings_row.max_copies == 7
    assert settings_row.max_images == 8
    assert settings_row.max_sheets == 9
    assert settings_row.max_quantity_cards == 10
    changes = list(SettingChange.objects.filter(section="shop"))
    assert {change.field_key for change in changes} == {
        "shop_name",
        "shop_phone",
        "shop_address",
        "gap_mm",
        "max_copies",
        "max_images",
        "max_sheets",
        "max_quantity_cards",
    }
    assert all(change.changed_by == "owner" for change in changes)
    assert all(change.changed_at is not None for change in changes)

    response = owner_client.get(reverse("shop:service_multi"))
    assert response.status_code == 200
    service_html = response.content.decode("utf-8")
    assert "حتى 8 صورة" in service_html
    assert "بلا حد" not in service_html

    # The new quantity cap is enforced by the order flow.
    response = owner_client.post(reverse("shop:new_order"), {"card_type": "wedding"})
    assert response.status_code == 302
    response = owner_client.post(
        reverse("shop:customer"),
        {"name": "Test Customer", "phone": "01000000000"},
    )
    assert response.status_code == 302
    response = owner_client.post(
        reverse("shop:card_data"),
        {"name": "Test Customer", "date": "2026-12-29", "phone": "01000000000"},
    )
    assert response.status_code == 302
    response = owner_client.post(reverse("shop:confirm"), {})
    assert response.status_code == 302
    response = owner_client.post(
        reverse("shop:quantity_paper"),
        {"quantity_cards": "11", "paper_type_id": str(paper.pk)},
    )
    assert response.status_code == 400


def test_template_toggle_logs_old_and_new_state(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    template = Template.objects.create(
        card_type="wedding",
        name="قالب أفراح",
        design_file="",
        is_active=True,
    )
    response = owner_client.post(
        reverse("shop:settings"),
        {"section": "templates", "template_id": str(template.pk), "is_active": "false"},
    )
    assert response.status_code == 302
    template.refresh_from_db()
    assert template.is_active is False
    assert composition.active_templates_for_card_type("wedding") == []
    change = SettingChange.objects.get(section="templates")
    assert change.field_key == "is_active"
    assert change.old_value == "مفعل"
    assert change.new_value == "معطل"
    assert change.changed_by == "owner"

    response = owner_client.post(
        reverse("shop:settings"),
        {"section": "templates", "template_id": str(template.pk), "is_active": "true"},
    )
    assert response.status_code == 302
    template.refresh_from_db()
    assert template.is_active is True
    assert len(composition.active_templates_for_card_type("wedding")) == 1


# --- Change log --------------------------------------------------------------


def test_change_log_records_only_changed_fields_with_old_and_new_values(
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    paper.stock_sheets = 10
    paper.low_stock_threshold_sheets = 2
    paper.save(update_fields=["stock_sheets", "low_stock_threshold_sheets", "updated_at"])

    response = owner_client.post(
        reverse("shop:settings"),
        _paper_update_payload(paper, stock_sheets="7"),
    )
    assert response.status_code == 302
    changes = list(SettingChange.objects.order_by("changed_at", "pk"))
    assert len(changes) == 1
    change = changes[0]
    assert change.section == "papers"
    assert change.entity_type == "paper"
    assert change.entity_id == paper.pk
    assert change.field_key == "stock_sheets"
    assert change.old_value == "10"
    assert change.new_value == "7"
    assert change.changed_by == "owner"
    assert change.changed_at is not None

    # Saving identical values logs nothing.
    response = owner_client.post(
        reverse("shop:settings"),
        _paper_update_payload(paper, stock_sheets="7"),
    )
    assert response.status_code == 302
    assert SettingChange.objects.count() == 1

    response = owner_client.get(reverse("shop:settings"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "المخزون" in html
    assert "10" in html
    assert "7" in html
    assert "owner" in html
    assert "الورق والخامات" in html


# --- Stock handling ----------------------------------------------------------


def test_low_stock_warning_is_shown_in_settings_and_paper_choice_screens(
    operator_client: Client,
    owner_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    paper.stock_sheets = 3
    paper.low_stock_threshold_sheets = 5
    paper.save(update_fields=["stock_sheets", "low_stock_threshold_sheets", "updated_at"])

    response = owner_client.get(reverse("shop:settings"))
    assert response.status_code == 200
    assert "تنبيه: مخزون ورق سميك منخفض. المتبقي 3 ورقة." in response.content.decode("utf-8")

    # quantity_paper requires a draft; walk to the quantity screen.
    response = operator_client.post(reverse("shop:new_order"), {"card_type": "wedding"})
    assert response.status_code == 302
    response = operator_client.post(
        reverse("shop:customer"),
        {"name": "Test Customer", "phone": "01000000000"},
    )
    assert response.status_code == 302
    response = operator_client.post(
        reverse("shop:card_data"),
        {"name": "Test Customer", "date": "2026-12-29", "phone": "01000000000"},
    )
    assert response.status_code == 302
    response = operator_client.post(reverse("shop:confirm"), {})
    assert response.status_code == 302
    response = operator_client.get(reverse("shop:quantity_paper"))
    assert response.status_code == 200
    assert "تنبيه: مخزون ورق سميك منخفض. المتبقي 3 ورقة." in response.content.decode("utf-8")

    response = operator_client.post(reverse("shop:new_order"), {"card_type": "wedding"})
    assert response.status_code == 302
    response = operator_client.post(
        reverse("shop:customer"),
        {"name": "Test Customer", "phone": "01000000000"},
    )
    assert response.status_code == 302
    response = operator_client.get(reverse("shop:service_single"))
    assert response.status_code == 200
    assert "تنبيه: مخزون ورق سميك منخفض. المتبقي 3 ورقة." in response.content.decode("utf-8")


def test_production_deducts_tracked_stock_blocks_insufficient_and_restores(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    paper.stock_sheets = 2
    paper.save(update_fields=["stock_sheets", "updated_at"])

    order = _walk_to_preview(operator_client, shop_data)
    approvals_before = Approval.objects.filter(order=order).count()
    response = operator_client.post(reverse("shop:approve_preview", args=[order.pk]), {})
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "المخزون غير كافٍ من ورق سميك" in html
    assert "المطلوب 3 ورقة والمتاح 2 ورقة" in html
    order.refresh_from_db()
    paper.refresh_from_db()
    assert order.status == "preview"
    assert order.status != "in_production"
    assert paper.stock_sheets == 2
    assert Approval.objects.filter(order=order).count() == approvals_before

    paper.stock_sheets = 10
    paper.save(update_fields=["stock_sheets", "updated_at"])
    response = operator_client.post(reverse("shop:approve_preview", args=[order.pk]), {})
    assert response.status_code == 302
    order.refresh_from_db()
    paper.refresh_from_db()
    assert order.status == "in_production"
    assert paper.stock_sheets == 7

    use_cases.cancel_order(order, reason="طلب العميل الإلغاء")
    order.refresh_from_db()
    paper.refresh_from_db()
    assert order.status == "canceled"
    assert paper.stock_sheets == 10


def test_delete_order_use_case_restores_tracked_stock(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    paper.stock_sheets = 10
    paper.save(update_fields=["stock_sheets", "updated_at"])
    order = _walk_to_preview(operator_client, shop_data)
    response = operator_client.post(reverse("shop:approve_preview", args=[order.pk]), {})
    assert response.status_code == 302
    paper.refresh_from_db()
    assert paper.stock_sheets == 7

    composition.delete_order(order)
    paper.refresh_from_db()
    assert paper.stock_sheets == 10
    assert not Order.objects.filter(pk=order.pk).exists()


def test_untracked_paper_stock_is_never_checked_or_deducted(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["normal_paper"]
    assert isinstance(paper, PaperType)
    assert paper.stock_sheets is None
    order = _walk_to_preview(
        operator_client,
        shop_data,
        quantity_cards=100,
        paper_key="normal_paper",
    )
    response = operator_client.post(reverse("shop:approve_preview", args=[order.pk]), {})
    assert response.status_code == 302
    order.refresh_from_db()
    paper.refresh_from_db()
    assert order.status == "in_production"
    assert paper.stock_sheets is None


def test_service_confirm_deducts_tracked_stock_and_rolls_back_when_insufficient(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    paper.stock_sheets = 2
    paper.save(update_fields=["stock_sheets", "updated_at"])
    image_path = _make_image(tmp_path, "service.png")
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": _uploaded_image(image_path),
            "width_cm": "10",
            "height_cm": "15",
            "copies": "17",
            "paper_type_id": str(paper.pk),
            "fit_mode": "fit",
        },
    )
    assert response.status_code == 200
    assert "3" in response.content.decode("utf-8")
    runs_before = ServiceRun.objects.count()
    response = operator_client.post(reverse("shop:service_confirm"), {})
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "المخزون غير كافٍ من ورق سميك" in html
    assert "المطلوب 3 ورقة والمتاح 2 ورقة" in html
    assert ServiceRun.objects.count() == runs_before
    paper.refresh_from_db()
    assert paper.stock_sheets == 2

    paper.stock_sheets = 3
    paper.save(update_fields=["stock_sheets", "updated_at"])
    response = operator_client.post(reverse("shop:service_confirm"), {})
    assert response.status_code == 200
    assert "اطبع الصفحة" in response.content.decode("utf-8")
    run = ServiceRun.objects.order_by("-pk").first()
    assert run is not None
    assert run.sheet_count == 3
    paper.refresh_from_db()
    assert paper.stock_sheets == 0
