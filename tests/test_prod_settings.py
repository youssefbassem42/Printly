import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_prod_import(secret_key: str | None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if secret_key is None:
        env.pop("DJANGO_SECRET_KEY", None)
    else:
        env["DJANGO_SECRET_KEY"] = secret_key
    env["PYTHONPATH"] = str(REPO_ROOT)
    code = (
        "from config.settings import prod; "
        "print(prod.DEBUG, prod.ALLOWED_HOSTS, prod.SECRET_KEY)"
    )
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_prod_requires_secret_key_from_environment() -> None:
    completed = _run_prod_import(None)
    assert completed.returncode != 0
    assert "ImproperlyConfigured" in completed.stderr
    assert "DJANGO_SECRET_KEY" in completed.stderr


def test_prod_disables_debug_and_sets_explicit_hosts() -> None:
    completed = _run_prod_import("production-test-secret")
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "False ['127.0.0.1', 'localhost'] production-test-secret"
