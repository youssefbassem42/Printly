from typing import cast

import pytest
from django.test import Client
from django.urls import reverse

from shop import composition
from shop.adapters.db.models import (
    Approval,
    Order,
    PaperType,
    PreviewVersion,
    StatusEvent,
)


def _walk_to_preview(
    client: Client,
    shop_data: dict[str, object],
) -> Order:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    assert client.post(reverse("shop:new_order"), {"card_type": "wedding"}).status_code == 302
    assert (
        client.post(
            reverse("shop:customer"),
            {"name": "Test Customer", "phone": "01000000000"},
        ).status_code
        == 302
    )
    assert (
        client.post(
            reverse("shop:card_data"),
            {"name": "Test Customer", "date": "2026-12-29", "phone": "01000000000"},
        ).status_code
        == 302
    )
    assert client.post(reverse("shop:confirm"), {}).status_code == 302
    assert (
        client.post(
            reverse("shop:quantity_paper"),
            {"quantity_cards": "13", "paper_type_id": str(paper.pk)},
        ).status_code
        == 302
    )
    order = Order.objects.order_by("-pk").first()
    assert order is not None
    assert (
        client.post(reverse("shop:start_preview", args=[order.pk]), {}).status_code == 302
    )
    order.refresh_from_db()
    return cast(Order, order)


def test_approval_sequence_failure_rolls_back_order_approval_and_run(
    operator_client: Client,
    shop_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order = _walk_to_preview(operator_client, shop_data)
    current_run = composition.get_current_run(order)
    assert current_run is not None
    order_snapshot = {
        field: getattr(order, field)
        for field in ("status", "updated_at", "total_piasters")
    }
    run_snapshot = {
        field: getattr(current_run, field)
        for field in ("is_current", "print_file_path", "sheet_count", "updated_at")
    }
    approvals_before = Approval.objects.filter(order=order).count()
    events_before = StatusEvent.objects.filter(order=order).count()
    previews_before = PreviewVersion.objects.filter(order=order).count()

    monkeypatch.setattr(composition, "print_file_exists", lambda path: False)
    response = operator_client.post(reverse("shop:approve_preview", args=[order.pk]), {})
    assert response.status_code == 400
    order.refresh_from_db()
    current_run.refresh_from_db()
    assert {
        field: getattr(order, field)
        for field in ("status", "updated_at", "total_piasters")
    } == order_snapshot
    assert {
        field: getattr(current_run, field)
        for field in ("is_current", "print_file_path", "sheet_count", "updated_at")
    } == run_snapshot
    assert Approval.objects.filter(order=order).count() == approvals_before
    assert StatusEvent.objects.filter(order=order).count() == events_before
    assert PreviewVersion.objects.filter(order=order).count() == previews_before
    assert order.status == "preview"
    assert current_run.is_current is True
    assert current_run.print_file_path == ""


def test_payment_failure_rolls_back_recorded_payment(
    operator_client: Client,
    shop_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from shop.adapters.db.models import Payment

    order = _walk_to_preview(operator_client, shop_data)
    payments_before = Payment.objects.filter(order=order).count()

    def create_then_fail(**kwargs: object) -> object:
        Payment.objects.create(**kwargs)
        raise ValueError("forced failure after payment insert")

    monkeypatch.setattr(composition, "payment_factory", create_then_fail)
    response = operator_client.post(
        reverse("shop:record_payment", args=[order.pk]),
        {"amount_pounds": "20.00"},
    )
    assert response.status_code == 400
    assert Payment.objects.filter(order=order).count() == payments_before
