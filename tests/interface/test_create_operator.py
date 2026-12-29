from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError


def test_create_operator_reads_password_only_through_getpass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompts: list[str] = []

    def fake_getpass(prompt: str = "") -> str:
        prompts.append(prompt)
        return "typed-secret"

    monkeypatch.setattr("shop.management.commands.create_operator.getpass", fake_getpass)
    output = StringIO()
    call_command("create_operator", username="operator", stdout=output)
    user = get_user_model().objects.get(username="operator")
    assert prompts == ["Operator password: "]
    assert user.check_password("typed-secret")
    assert "operator account ready" in output.getvalue()


def test_create_operator_rejects_password_flag() -> None:
    with pytest.raises(TypeError, match="Unknown option"):
        call_command("create_operator", username="operator", password="flag-secret")


def test_create_operator_rejects_empty_getpass_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "shop.management.commands.create_operator.getpass",
        lambda prompt="": "",
    )
    with pytest.raises(CommandError):
        call_command("create_operator", username="operator")
