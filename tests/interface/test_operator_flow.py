from pathlib import Path
from typing import cast

import fitz
import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from shop import composition
from shop.adapters.db.models import (
    Approval,
    Design,
    ImpositionRun,
    Order,
    PaperType,
    Payment,
    PreviewVersion,
    StatusEvent,
)
from shop.application import use_cases
from shop.application.formatting import format_piasters
from shop.application.use_cases import ProductionBlocked


def _thick_paper_id(shop_data: dict[str, object]) -> int:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    return int(paper.pk)


def _walk_to_priced_order(
    client: Client,
    shop_data: dict[str, object],
    *,
    quantity_cards: int = 13,
) -> Order:
    response = client.post(
        reverse("shop:new_order"),
        {"card_type": "wedding"},
    )
    assert response.status_code == 302
    assert response.url == reverse("shop:customer")

    response = client.post(
        reverse("shop:customer"),
        {"name": "Test Customer", "phone": "01000000000"},
    )
    assert response.status_code == 302
    assert response.url == reverse("shop:card_data")

    response = client.post(
        reverse("shop:card_data"),
        {
            "name": "Test Customer",
            "date": "2026-12-29",
            "phone": "01000000000",
        },
    )
    assert response.status_code == 302
    assert response.url == reverse("shop:confirm")

    response = client.post(reverse("shop:confirm"), {})
    assert response.status_code == 302
    assert response.url == reverse("shop:quantity_paper")

    response = client.post(
        reverse("shop:quantity_paper"),
        {
            "quantity_cards": str(quantity_cards),
            "paper_type_id": str(_thick_paper_id(shop_data)),
        },
    )
    assert response.status_code == 302
    order = Order.objects.order_by("-pk").first()
    assert order is not None
    order = cast(Order, order)
    assert response.url == reverse("shop:price", args=[order.pk])
    assert order.status == "draft"
    return order


def _start_preview(client: Client, order: Order) -> PreviewVersion:
    response = client.post(reverse("shop:start_preview", args=[order.pk]), {})
    assert response.status_code == 302
    assert response.url == reverse("shop:preview", args=[order.pk])
    order.refresh_from_db()
    assert order.status == "preview"
    preview = PreviewVersion.objects.filter(order=order).order_by("-version_no").first()
    assert preview is not None
    return cast(PreviewVersion, preview)


def _walk_to_print_screen(
    client: Client,
    shop_data: dict[str, object],
) -> Order:
    order = _walk_to_priced_order(client, shop_data)
    _start_preview(client, order)
    response = client.post(reverse("shop:approve_preview", args=[order.pk]), {})
    assert response.status_code == 302
    assert response.url == reverse("shop:print_screen", args=[order.pk])
    order.refresh_from_db()
    assert order.status == "in_production"
    return order


def test_whole_flow_13_cards_thick_paper_ends_delivered(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    order = _walk_to_priced_order(operator_client, shop_data, quantity_cards=13)

    price_response = operator_client.get(reverse("shop:price", args=[order.pk]))
    assert price_response.status_code == 200
    assert "65.00" in price_response.content.decode("utf-8")
    assert "35.00" in price_response.content.decode("utf-8")

    payment_response = operator_client.post(
        reverse("shop:record_payment", args=[order.pk]),
        {"amount_pounds": "20.00"},
    )
    assert payment_response.status_code == 302
    payment = Payment.objects.filter(order=order).first()
    assert payment is not None
    assert payment.amount_piasters == 2000

    preview = _start_preview(operator_client, order)
    preview_response = operator_client.get(reverse("shop:preview", args=[order.pk]))
    assert preview_response.status_code == 200
    assert "data:image/png;base64," in preview_response.content.decode("utf-8")
    assert preview.version_no == 1

    approve_response = operator_client.post(
        reverse("shop:approve_preview", args=[order.pk]),
        {},
    )
    assert approve_response.status_code == 302
    assert approve_response.url == reverse("shop:print_screen", args=[order.pk])
    order.refresh_from_db()
    assert order.status == "in_production"
    current_run = composition.get_current_run(order)
    assert current_run is not None
    assert current_run.print_file_path
    assert Path(current_run.print_file_path).is_file()

    print_response = operator_client.get(reverse("shop:print_screen", args=[order.pk]))
    assert print_response.status_code == 200

    file_response = operator_client.get(reverse("shop:print_file", args=[order.pk]))
    assert file_response.status_code == 200
    assert file_response["Content-Type"] == "application/pdf"
    assert file_response.content.startswith(b"%PDF")

    ready_response = operator_client.post(
        reverse("shop:mark_ready", args=[order.pk]),
        {},
    )
    assert ready_response.status_code == 302
    assert ready_response.url == reverse("shop:ready", args=[order.pk])
    order.refresh_from_db()
    assert order.status == "ready"

    delivered_response = operator_client.post(
        reverse("shop:mark_delivered", args=[order.pk]),
        {},
    )
    assert delivered_response.status_code == 302
    order.refresh_from_db()
    assert order.status == "delivered"


def test_print_screen_shows_sheet_count_3_and_capacity_6(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    order = _walk_to_print_screen(operator_client, shop_data)
    response = operator_client.get(reverse("shop:print_screen", args=[order.pk]))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert 'data-sheet-count="3"' in html
    assert 'data-capacity="6"' in html
    assert "عدد الأوراق: 3" in html
    assert "السعة لكل ورقة: 6" in html
    assert "اطبع بالحجم الفعلي 100%" in html
    assert "لا تستخدم خيار الملاءمة للصفحة" in html


def test_order_with_no_payment_still_reaches_in_production(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    order = _walk_to_priced_order(operator_client, shop_data)
    assert Payment.objects.filter(order=order).count() == 0
    _start_preview(operator_client, order)
    response = operator_client.post(
        reverse("shop:approve_preview", args=[order.pk]),
        {},
    )
    assert response.status_code == 302
    order.refresh_from_db()
    assert order.status == "in_production"


def test_approval_on_older_preview_version_does_not_allow_in_production(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    order = _walk_to_priced_order(operator_client, shop_data)
    first_preview = _start_preview(operator_client, order)

    response = operator_client.post(
        reverse("shop:revise_preview", args=[order.pk]),
        {"note": "customer asked to change the date"},
    )
    assert response.status_code == 302
    PreviewVersion.objects.get(order=order, version_no=2)

    Approval.objects.create(
        order=order,
        preview_version=first_preview,
        approved_by="Test Customer",
        approved_at=timezone.now(),
        channel="in_person",
    )
    order.set_status("approved", actor="customer", reason="old preview approval")
    order.refresh_from_db()
    assert order.status == "approved"

    current_run = ImpositionRun.objects.filter(order=order, is_current=True).first()
    assert current_run is not None
    print_path = tmp_path / "existing-print.pdf"
    print_path.write_bytes(b"%PDF-1.4\n")
    current_run.print_file_path = str(print_path)
    current_run.save(update_fields=["print_file_path", "updated_at"])

    with pytest.raises(ProductionBlocked):
        use_cases.start_production(
            order,
            get_current_run=composition.get_current_run,
            get_latest_approval=composition.get_latest_approval,
            print_file_exists=composition.print_file_exists,
            get_latest_preview=composition.get_latest_preview,
        )
    order.refresh_from_db()
    assert order.status == "approved"


def test_revision_creates_new_preview_version_and_returns_to_preview(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    order = _walk_to_priced_order(operator_client, shop_data)
    first_preview = _start_preview(operator_client, order)

    response = operator_client.post(
        reverse("shop:revise_preview", args=[order.pk]),
        {"note": "change the customer name"},
    )
    assert response.status_code == 302
    assert response.url == reverse("shop:preview", args=[order.pk])
    order.refresh_from_db()
    assert order.status == "preview"
    previews = list(PreviewVersion.objects.filter(order=order).order_by("version_no"))
    assert len(previews) == 2
    assert previews[0].pk == first_preview.pk
    assert previews[1].version_no == 2
    assert previews[1].note == "change the customer name"
    events = list(StatusEvent.objects.filter(order=order).order_by("pk"))
    assert [event.to_status for event in events[-2:]] == ["revision", "preview"]


def test_invoice_pdf_is_produced_with_order_number_and_total(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    order = _walk_to_print_screen(operator_client, shop_data)
    assert (
        operator_client.post(
            reverse("shop:mark_ready", args=[order.pk]),
            {},
        ).status_code
        == 302
    )
    assert (
        operator_client.post(
            reverse("shop:mark_delivered", args=[order.pk]),
            {},
        ).status_code
        == 302
    )

    response = operator_client.get(reverse("shop:invoice", args=[order.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert order.total_piasters is not None
    pdf = fitz.open(stream=response.content, filetype="pdf")
    try:
        assert pdf.page_count == 1
        text = "".join(page.get_text() for page in pdf)
    finally:
        pdf.close()
    assert str(order.pk) in text
    assert format_piasters(order.total_piasters) in text


def test_low_resolution_design_requires_explicit_confirmation(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    order = _walk_to_priced_order(operator_client, shop_data)
    design = Design.objects.filter(order=order).order_by("-pk").first()
    assert design is not None
    low_res_file = tmp_path / "low-res.png"
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 10, 10), False)
    pixmap.save(str(low_res_file))
    design.file = str(low_res_file)
    design.save(update_fields=["file", "updated_at"])
    _start_preview(operator_client, order)
    preview_response = operator_client.get(reverse("shop:preview", args=[order.pk]))
    assert preview_response.status_code == 200
    preview_html = preview_response.content.decode("utf-8")
    assert "أقل من 300" in preview_html
    assert "غير واضحة" in preview_html
    assert 'name="confirm_low_resolution"' in preview_html

    response = operator_client.post(reverse("shop:approve_preview", args=[order.pk]), {})
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "أقل من 300" in html
    assert "غير واضحة" in html
    assert 'name="confirm_low_resolution"' in html
    order.refresh_from_db()
    assert order.status == "preview"
    assert Approval.objects.filter(order=order).count() == 0
    assert ImpositionRun.objects.get(order=order, is_current=True).print_file_path == ""

    confirmed = operator_client.post(
        reverse("shop:approve_preview", args=[order.pk]),
        {"confirm_low_resolution": "yes"},
    )
    assert confirmed.status_code == 302
    assert confirmed.url == reverse("shop:print_screen", args=[order.pk])
    order.refresh_from_db()
    assert order.status == "in_production"
    assert ImpositionRun.objects.get(order=order, is_current=True).print_file_path
    print_response = operator_client.get(reverse("shop:print_screen", args=[order.pk]))
    assert print_response.status_code == 200
    print_html = print_response.content.decode("utf-8")
    assert "أقل من 300" in print_html
    assert "غير واضحة" in print_html
