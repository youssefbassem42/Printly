"""Template context shared by every operator screen."""

from __future__ import annotations

from django.conf import settings

_NAV_SECTIONS: dict[str, str] = {
    "board": "board",
    "new_order": "orders",
    "customer": "orders",
    "select_template": "orders",
    "card_data": "orders",
    "design_upload": "orders",
    "confirm": "orders",
    "quantity_paper": "orders",
    "price": "orders",
    "record_payment": "orders",
    "start_preview": "orders",
    "preview": "orders",
    "approve_preview": "orders",
    "revise_preview": "orders",
    "print_screen": "orders",
    "print_file": "orders",
    "print_to_printer": "orders",
    "mark_ready": "orders",
    "ready": "orders",
    "mark_delivered": "orders",
    "invoice": "orders",
    "service_single": "services",
    "service_multi": "services",
    "service_confirm": "services",
    "service_print_file": "services",
}


def shop_display(request: object) -> dict[str, object]:
    match = getattr(request, "resolver_match", None)
    url_name = str(getattr(match, "url_name", "") or "")
    return {
        "shop_demo_banner": bool(getattr(settings, "SHOP_DEMO_BANNER", False)),
        "shop_demo_banner_text": str(
            getattr(settings, "SHOP_DEMO_BANNER_TEXT", "نسخة تجريبية، البيانات للعرض فقط")
        ),
        "nav_section": _NAV_SECTIONS.get(url_name, ""),
    }
