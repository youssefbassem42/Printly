from __future__ import annotations

import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403


def _required_secret_key() -> str:
    secret_key = os.environ.get("DJANGO_SECRET_KEY", "").strip()
    if not secret_key:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY is required for production")
    return secret_key


def _allowed_hosts() -> list[str]:
    raw_hosts = os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")
    hosts = [host.strip() for host in raw_hosts.split(",") if host.strip()]
    if not hosts:
        raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must not be empty in production")
    return hosts


DEBUG = False
ALLOWED_HOSTS = _allowed_hosts()
SECRET_KEY = _required_secret_key()
