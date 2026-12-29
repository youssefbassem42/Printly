"""Template context shared by every operator screen."""

from __future__ import annotations

from django.conf import settings


def shop_display(request: object) -> dict[str, object]:
    del request
    return {
        "shop_demo_banner": bool(getattr(settings, "SHOP_DEMO_BANNER", False)),
        "shop_demo_banner_text": str(
            getattr(settings, "SHOP_DEMO_BANNER_TEXT", "نسخة تجريبية، البيانات للعرض فقط")
        ),
    }
