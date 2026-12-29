import importlib

import django
import pytest
from django.conf import settings


def test_django_version_is_the_pin() -> None:
    assert django.get_version() == "5.2.20"


def test_settings_are_loaded() -> None:
    assert settings.TIME_ZONE == "Africa/Cairo"


@pytest.mark.parametrize(
    "module", ["shop.domain", "shop.application", "shop.adapters", "shop.interface"]
)
def test_layer_package_imports(module: str) -> None:
    importlib.import_module(module)
