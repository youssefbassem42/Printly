from django.test import Client, override_settings
from django.urls import reverse

from shop.adapters.db.models import Order, PaperType

DEMO_BANNER = "نسخة تجريبية، البيانات للعرض فقط"


def test_demo_banner_is_at_top_of_login_and_operator_screen(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    with override_settings(SHOP_DEMO_BANNER=True):
        login_response = Client().get(reverse("shop:login"))
        assert login_response.status_code == 200
        login_html = login_response.content.decode("utf-8")
        assert DEMO_BANNER in login_html
        assert login_html.index(DEMO_BANNER) < login_html.index("<main>")

        screen_response = operator_client.get(reverse("shop:new_order"))
        assert screen_response.status_code == 200
        screen_html = screen_response.content.decode("utf-8")
        assert DEMO_BANNER in screen_html
        assert screen_html.index(DEMO_BANNER) < screen_html.index("<header>")


def test_demo_banner_is_hidden_when_disabled(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    with override_settings(SHOP_DEMO_BANNER=False):
        response = operator_client.get(reverse("shop:new_order"))
    assert response.status_code == 200
    assert DEMO_BANNER not in response.content.decode("utf-8")


def test_visiting_card_screen_has_four_template_fields(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    del shop_data
    assert (
        operator_client.post(
            reverse("shop:new_order"), {"card_type": "visiting_card"}
        ).status_code
        == 302
    )
    assert (
        operator_client.post(
            reverse("shop:customer"),
            {"name": "Test Customer", "phone": "01000000000"},
        ).status_code
        == 302
    )
    response = operator_client.get(reverse("shop:card_data"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    for field_name in ("name", "title", "phone", "address"):
        assert f'name="{field_name}"' in html
    assert 'name="date"' not in html


def test_quantity_screen_can_override_deposit_to_zero(
    operator_client: Client,
    shop_data: dict[str, object],
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    selection = operator_client.post(reverse("shop:new_order"), {"card_type": "wedding"})
    assert selection.status_code == 302
    assert (
        operator_client.post(
            reverse("shop:customer"),
            {"name": "Test Customer", "phone": "01000000000"},
        ).status_code
        == 302
    )
    assert (
        operator_client.post(
            reverse("shop:card_data"),
            {
                "name": "Test Customer",
                "date": "2026-12-29",
                "phone": "01000000000",
            },
        ).status_code
        == 302
    )
    assert operator_client.post(reverse("shop:confirm"), {}).status_code == 302
    response = operator_client.post(
        reverse("shop:quantity_paper"),
        {
            "quantity_cards": "13",
            "paper_type_id": str(paper.pk),
            "no_deposit": "on",
        },
    )
    assert response.status_code == 302
    order = Order.objects.order_by("-pk").first()
    assert order is not None
    assert order.deposit_percent_override == 0
    assert order.deposit_required_piasters == 0
    assert order.total_piasters == 6500
