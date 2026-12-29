from typing import cast

import pytest
from django.test import Client
from django.urls import reverse

from shop import composition
from shop.adapters.db.models import Order, PaperType


def _approved_order(client: Client, shop_data: dict[str, object]) -> Order:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    client.post(reverse("shop:new_order"), {"card_type": "wedding"})
    client.post(reverse("shop:customer"), {"name": "Test Customer", "phone": "01000000000"})
    client.post(
        reverse("shop:card_data"),
        {"name": "Test Customer", "date": "2026-12-29", "phone": "01000000000"},
    )
    client.post(reverse("shop:confirm"), {})
    client.post(
        reverse("shop:quantity_paper"),
        {"quantity_cards": "13", "paper_type_id": str(paper.pk)},
    )
    order = Order.objects.order_by("-pk").first()
    assert order is not None
    client.post(reverse("shop:start_preview", args=[order.pk]), {})
    client.post(reverse("shop:approve_preview", args=[order.pk]), {})
    order.refresh_from_db()
    return cast(Order, order)


def test_print_screen_offers_one_click_default_printer_button(
    operator_client: Client,
    shop_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order = _approved_order(operator_client, shop_data)
    monkeypatch.setattr(composition, "printing_available", lambda: True)
    response = operator_client.get(reverse("shop:print_screen", args=[order.pk]))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert reverse("shop:print_to_printer", args=[order.pk]) in html
    assert "طباعة على الطابعة الافتراضية" in html


def test_one_click_print_sends_current_pdf_and_redirects(
    operator_client: Client,
    shop_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order = _approved_order(operator_client, shop_data)
    sent: list[str] = []

    def fake_send(path: str) -> bool:
        sent.append(path)
        return True

    monkeypatch.setattr(composition, "printing_available", lambda: True)
    monkeypatch.setattr(composition, "send_file_to_default_printer", fake_send)
    response = operator_client.post(reverse("shop:print_to_printer", args=[order.pk]), {})
    assert response.status_code == 302
    assert response.url == f"{reverse('shop:print_screen', args=[order.pk])}?sent=1"
    run = composition.get_current_run(order)
    assert run is not None
    assert sent == [run.print_file_path]
    screen = operator_client.get(response.url)
    assert "تم إرسال الملف إلى الطابعة الافتراضية" in screen.content.decode("utf-8")


def test_print_screen_still_works_when_printing_unavailable(
    operator_client: Client,
    shop_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order = _approved_order(operator_client, shop_data)
    monkeypatch.setattr(composition, "printing_available", lambda: False)

    def must_not_send(path: str) -> bool:
        raise AssertionError(f"printer should not be called: {path}")

    monkeypatch.setattr(composition, "send_file_to_default_printer", must_not_send)
    screen = operator_client.get(reverse("shop:print_screen", args=[order.pk]))
    assert screen.status_code == 200
    html = screen.content.decode("utf-8")
    assert "الطباعة المباشرة غير متاحة" in html
    assert reverse("shop:print_file", args=[order.pk]) in html
    assert reverse("shop:print_to_printer", args=[order.pk]) not in html

    response = operator_client.post(reverse("shop:print_to_printer", args=[order.pk]), {})
    assert response.status_code == 200
    assert "الطباعة المباشرة غير متاحة" in response.content.decode("utf-8")


def test_print_failure_keeps_app_working(
    operator_client: Client,
    shop_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order = _approved_order(operator_client, shop_data)
    monkeypatch.setattr(composition, "printing_available", lambda: True)
    monkeypatch.setattr(
        composition,
        "send_file_to_default_printer",
        lambda path: False,
    )
    response = operator_client.post(reverse("shop:print_to_printer", args=[order.pk]), {})
    assert response.status_code == 200
    assert "تعذر إرسال الملف" in response.content.decode("utf-8")


def test_print_endpoint_rejects_non_post_and_unknown_fields(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    order = _approved_order(operator_client, shop_data)
    url = reverse("shop:print_to_printer", args=[order.pk])
    assert operator_client.get(url).status_code == 405
    response = operator_client.post(url, {"operator_judgement": "x"})
    assert response.status_code == 400
