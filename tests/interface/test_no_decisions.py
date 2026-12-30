from django.test import Client
from django.urls import reverse

from shop.adapters.db.models import (
    Approval,
    Customer,
    Order,
    PaperType,
    Payment,
    PreviewVersion,
)


def _assert_rtl_screen(response_content: bytes) -> str:
    html = response_content.decode("utf-8")
    assert '<html dir="rtl" lang="ar">' in html
    return html


def _assert_rejects_unknown(
    client: Client,
    url: str,
    valid_fields: dict[str, str],
) -> None:
    response = client.post(url, {**valid_fields, "operator_judgement": "x"})
    assert response.status_code == 400
    assert "طلب غير صالح" in response.content.decode("utf-8")


def _post_documented(
    client: Client,
    url: str,
    valid_fields: dict[str, str],
) -> None:
    _assert_rejects_unknown(client, url, valid_fields)
    response = client.post(url, valid_fields)
    assert response.status_code == 302


def test_every_flow_url_renders_and_each_post_rejects_unknown_fields(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)

    response = operator_client.get(reverse("shop:new_order"))
    assert response.status_code == 200
    html = _assert_rtl_screen(response.content)
    assert "الخطوة 1 من 10" in html
    assert len([line for line in html.splitlines() if '<button class="choice-button"' in line]) == 7

    _post_documented(
        operator_client,
        reverse("shop:new_order"),
        {"card_type": "wedding"},
    )

    response = operator_client.get(reverse("shop:customer"))
    assert response.status_code == 200
    html = _assert_rtl_screen(response.content)
    assert "الخطوة 2 من 10" in html
    assert "رجوع" in html
    customers_before = Customer.objects.count()
    _assert_rejects_unknown(
        operator_client,
        reverse("shop:customer"),
        {"name": "Test Customer", "phone": "01000000000"},
    )
    assert Customer.objects.count() == customers_before
    _post_documented(
        operator_client,
        reverse("shop:customer"),
        {"name": "Test Customer", "phone": "01000000000"},
    )

    response = operator_client.get(reverse("shop:card_data"))
    assert response.status_code == 200
    html = _assert_rtl_screen(response.content)
    assert "الخطوة 4 من 10" in html
    assert "رجوع" in html
    _post_documented(
        operator_client,
        reverse("shop:card_data"),
        {"name": "Test Customer", "date": "2026-12-29", "phone": "01000000000"},
    )

    response = operator_client.get(reverse("shop:confirm"))
    assert response.status_code == 200
    html = _assert_rtl_screen(response.content)
    assert "الخطوة 5 من 10" in html
    assert "العميل قرأ ووافق" in html
    _post_documented(operator_client, reverse("shop:confirm"), {})

    response = operator_client.get(reverse("shop:quantity_paper"))
    assert response.status_code == 200
    html = _assert_rtl_screen(response.content)
    assert "الخطوة 6 من 10" in html
    assert "65.00" not in html
    orders_before = Order.objects.count()
    _assert_rejects_unknown(
        operator_client,
        reverse("shop:quantity_paper"),
        {"quantity_cards": "13", "paper_type_id": str(paper.pk)},
    )
    assert Order.objects.count() == orders_before
    _post_documented(
        operator_client,
        reverse("shop:quantity_paper"),
        {"quantity_cards": "13", "paper_type_id": str(paper.pk)},
    )

    order = Order.objects.order_by("-pk").first()
    assert order is not None

    response = operator_client.get(reverse("shop:price", args=[order.pk]))
    assert response.status_code == 200
    html = _assert_rtl_screen(response.content)
    assert "الخطوة 7 من 10" in html
    assert f"رقم الطلب: {order.pk}" in html
    assert "Test Customer" in html
    payments_before = Payment.objects.count()
    _assert_rejects_unknown(
        operator_client,
        reverse("shop:record_payment", args=[order.pk]),
        {"amount_pounds": "20.00"},
    )
    assert Payment.objects.count() == payments_before
    _post_documented(
        operator_client,
        reverse("shop:record_payment", args=[order.pk]),
        {"amount_pounds": "20.00"},
    )

    previews_before = PreviewVersion.objects.count()
    _assert_rejects_unknown(
        operator_client,
        reverse("shop:start_preview", args=[order.pk]),
        {},
    )
    assert PreviewVersion.objects.count() == previews_before
    _post_documented(
        operator_client,
        reverse("shop:start_preview", args=[order.pk]),
        {},
    )

    response = operator_client.get(reverse("shop:preview", args=[order.pk]))
    assert response.status_code == 200
    html = _assert_rtl_screen(response.content)
    assert "الخطوة 8 من 10" in html
    assert "العميل وافق" in html
    assert "تعديل" in html

    previews_before = PreviewVersion.objects.count()
    _assert_rejects_unknown(
        operator_client,
        reverse("shop:revise_preview", args=[order.pk]),
        {"note": "change the date"},
    )
    assert PreviewVersion.objects.count() == previews_before
    _post_documented(
        operator_client,
        reverse("shop:revise_preview", args=[order.pk]),
        {"note": "change the date"},
    )

    approvals_before = Approval.objects.count()
    _assert_rejects_unknown(
        operator_client,
        reverse("shop:approve_preview", args=[order.pk]),
        {},
    )
    assert Approval.objects.count() == approvals_before
    _post_documented(
        operator_client,
        reverse("shop:approve_preview", args=[order.pk]),
        {},
    )

    response = operator_client.get(reverse("shop:print_screen", args=[order.pk]))
    assert response.status_code == 200
    html = _assert_rtl_screen(response.content)
    assert "الخطوة 9 من 10" in html
    assert "تمت الطباعة" in html
    response = operator_client.get(reverse("shop:print_file", args=[order.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"

    order.refresh_from_db()
    assert order.status == "in_production"
    _assert_rejects_unknown(
        operator_client,
        reverse("shop:mark_ready", args=[order.pk]),
        {},
    )
    order.refresh_from_db()
    assert order.status == "in_production"
    _post_documented(
        operator_client,
        reverse("shop:mark_ready", args=[order.pk]),
        {},
    )

    response = operator_client.get(reverse("shop:ready", args=[order.pk]))
    assert response.status_code == 200
    html = _assert_rtl_screen(response.content)
    assert "الخطوة 10 من 10" in html
    assert "العميل استلم" in html
    order.refresh_from_db()
    assert order.status == "ready"
    _assert_rejects_unknown(
        operator_client,
        reverse("shop:mark_delivered", args=[order.pk]),
        {},
    )
    order.refresh_from_db()
    assert order.status == "ready"
    _post_documented(
        operator_client,
        reverse("shop:mark_delivered", args=[order.pk]),
        {},
    )

    order.refresh_from_db()
    assert order.status == "delivered"
    response = operator_client.get(reverse("shop:invoice", args=[order.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
