"""Create or update the single stage-5 operator account."""

from __future__ import annotations

import argparse
import os
from getpass import getpass

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):  # type: ignore[misc]
    help = "Create or update the single shop operator account."

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--username", default="operator")
        parser.add_argument("--password", default="")

    def handle(self, *args: object, **options: object) -> None:
        username = str(options.get("username") or "operator").strip()
        raw_password = options.get("password") or os.environ.get("SHOP_OPERATOR_PASSWORD", "")
        password = str(raw_password).strip()
        if not password:
            password = getpass("Operator password: ")
        if not username or not password:
            raise CommandError("username and password are required")
        user_model = get_user_model()
        user = user_model.objects.filter(username=username).first()
        if user is None:
            user = user_model(username=username)
        user.is_staff = False
        user.is_superuser = False
        user.set_password(password)
        user.save()
        user.groups.clear()
        user.user_permissions.clear()
        self.stdout.write(self.style.SUCCESS("operator account ready"))
