from django.apps import AppConfig


class ShopConfig(AppConfig):  # type: ignore[misc]
    default_auto_field = "django.db.models.BigAutoField"
    name = "shop"

    def import_models(self) -> None:
        super().import_models()
        from shop.adapters.db import models  # noqa: F401
