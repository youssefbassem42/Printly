# Stage 1 of 5: environment and pinned libraries

`AGENTS.md` and `docs/contracts-en.md` are in force and already read. This file adds only what stage 1 needs: the steps, the decisions already taken, the checks. It repeats no rule and relaxes none. If it appears to contradict `AGENTS.md`, stop and ask (AGENTS.md §11).

Numbering: the owner's five delivery stages are not the architecture's phases. This stage is the bootstrap half of architecture phase 0. Print `phase: 0` and `stage: 1 of 5` in your PLAN block. The backup/restore criterion in AGENTS.md §6 is the other half of phase 0, the owner tracks it, and it is not an open question here.

Outcome: a repository that exists and runs. Python 3.14.11 in `.venv`, four pinned packages, an empty Django project that boots, the four layer folders in place. No models, no business logic, no `shop/contracts.py`, no import-graph test.

## Decisions already made, do not choose

| Thing | Decision |
|---|---|
| project package | `config/` at repo root |
| settings | one module, `config/settings.py`. The base/local split is stage 2. |
| Django app | `shop`, `ShopConfig` in `shop/apps.py`, `name = "shop"` |
| layers | `shop/domain/`, `application/`, `adapters/`, `interface/`, each a package whose docstring states what it may import (§3) |
| tests | `tests/` at repo root, flat. Per-layer subfolders are stage 2. |
| database | SQLite, Django's default `db.sqlite3` |
| locale | `LANGUAGE_CODE = "ar"`, `TIME_ZONE = "Africa/Cairo"` |
| secret key | `os.environ.get("DJANGO_SECRET_KEY", "dev-only-not-a-secret")` |
| dependencies file | one `requirements.txt`, four `==` pins, alphabetical. No dev/prod split now. |
| test bootstrap | `pytest-django` is not installed. `tests/conftest.py` calls `django.setup()`. |
| commit | do not commit. Leave the tree uncommitted so `git status` is the file list. |

## Versions: pin exactly these

```
Python 3.14.11
Django 5.2.20     (LTS, extended support to April 2028)
pytest 9.2.0
ruff 0.17.8
mypy 2.5.0
```

5.2 LTS and not 6.1.4: 6.1 is current but its support ends December 2027, and this code runs on one shop PC for years. Python 3.14 and not 3.15: Django 5.2 supports 3.10 to 3.14 only. Do not move either number; if you believe one is wrong, stop (§11).

Confirm at run time: `python -V`, `python -c "import django; print(django.get_version())"`, `python -m pytest --version`, `ruff --version`, `mypy --version`. Each must print the pin. If a pin is yanked or does not resolve, stop and report it rather than taking a newer number. `PyMuPDF`, `hypothesis`, `pywin32` and `NSSM` are approved for later stages (§5) and are not installed now.

## Steps

### 1. Repo

```
git init                  # skip if .git exists
git status --short        # empty
```

`.gitignore`: `.venv/`, `__pycache__/`, `*.py[cod]`, `db.sqlite3`, `.env`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`.

### 2. Virtual environment

Windows: `py -3.14 -m venv .venv` then `.venv\Scripts\activate`
POSIX: `python3.14 -m venv .venv` then `source .venv/bin/activate`

```
python -V                 # Python 3.14.11
```

If 3.14 is not installed, stop and report the version you do have. Do not build on another version.

### 3. Requirements and install

`requirements.txt`, verbatim:

```
Django==5.2.20
mypy==2.5.0
pytest==9.2.0
ruff==0.17.8
```

```
python -m pip install --upgrade pip
python -m pip install -r requirements.txt    # ends: Successfully installed ...
python -m pip list --format=freeze
```

This stage is the approval §5 asks for: it writes `requirements.txt` and installs exactly these four. §5's ban on `pip install` inside a task applies from stage 2 on, and it still bans a fifth package here.

The four direct packages must match the pins. Everything else must be a dependency of one of them; if you cannot trace a package to one of the four, stop.

### 4. Django skeleton

```
django-admin startproject config .    # silent
python manage.py check                # System check identified no issues (0 silenced).
```

### 5. Files

```
.gitignore                     as in step 1
README.md                      project name, one line, the acceptance commands
manage.py                      from startproject, change `def main():` to `def main() -> None:`
pyproject.toml                 verbatim below
requirements.txt               as in step 3
config/__init__.py             from startproject, empty
config/settings.py             from startproject, plus the edits below
config/urls.py                 from startproject, plus the annotation below
config/wsgi.py, asgi.py        from startproject, untouched
shop/__init__.py               empty
shop/apps.py                   from django.apps import AppConfig; class ShopConfig(AppConfig): name = "shop", default_auto_field = "django.db.models.BigAutoField"
shop/migrations/__init__.py    empty
shop/domain/__init__.py        docstring: "Domain layer. Standard library only."
shop/application/__init__.py   docstring: "Application layer. May import domain and port definitions."
shop/adapters/__init__.py      docstring: "Adapters. May import domain, application, third-party libraries."
shop/interface/__init__.py     docstring: "Interface layer. May import application and composition."
tests/conftest.py              verbatim below
tests/test_smoke.py            verbatim below
```

Already present, do not edit: `AGENTS.md`, `docs/contracts-en.md`, `docs/architecture.pdf`, `docs/phase-1-spec.pdf`. If a PDF is missing, note it under `not verified` and continue.

`config/settings.py`, three edits and nothing else: add `import os` at the top; replace the generated `SECRET_KEY` with the line in the table above; append `"shop",` to `INSTALLED_APPS`. Set `LANGUAGE_CODE` and `TIME_ZONE` from the table. Leave `DEBUG`, `ALLOWED_HOSTS`, `USE_TZ` and `DATABASES` as generated.

`config/urls.py`: add `from django.urls.resolvers import URLPattern` and write `urlpatterns: list[URLPattern] = []`. mypy needs the annotation.

`pyproject.toml`, verbatim:

```toml
[tool.ruff]
line-length = 100
target-version = "py314"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM", "RUF"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]

[tool.mypy]
python_version = "3.14"
strict = true
# Django ships no type stubs, and a stubs package is not on the approved list.
ignore_missing_imports = true
files = ["config", "shop", "tests"]
```

`tests/conftest.py`, verbatim:

```python
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
```

`tests/test_smoke.py`, verbatim:

```python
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
```

### 6. Checks

```
ruff format .
ruff check .
mypy
python -m pytest -q
python manage.py check
python manage.py migrate
python manage.py makemigrations --check --dry-run
python -c "from config.wsgi import application; print(type(application).__name__)"
git status --short
```

Expected: `All checks passed!` · `Success: no issues found` · `6 passed` · `System check identified no issues (0 silenced).` · `No changes detected` · `WSGIHandler` · `git status` listing exactly the 19 files this stage creates, all `??`, nothing else.

Two of the six commands in §9 cannot run yet: `tests/test_import_graph.py` and the money-path `float` / `round` grep. Report them as `not verified: <command> (file does not exist yet)` per §1, and stub nothing. §9's `git diff --stat` shows nothing because nothing is committed; report `git status --short` in its place.

## You are done when

- `python -V` prints 3.14.11 and the four direct packages match the pins
- `ruff check .` prints `All checks passed!`
- `mypy` prints `Success: no issues found`
- `python -m pytest -q` prints `6 passed`, no skips
- `manage.py check` prints no issues and `makemigrations --check --dry-run` prints `No changes detected`
- the wsgi one-liner prints `WSGIHandler`
- `git status --short` lists exactly the 19 planned files and nothing else
- no `shop/contracts.py`, no `tests/test_import_graph.py`, no model, no view, no logic

## Stop and ask if

1. `python -V` is not 3.14.11, or 3.14 cannot be installed.
2. pip resolves a version other than a pin, or a pin is yanked.
3. A check needs a package that is not one of the four, for example `pytest-django`. That is a dependency proposal (§5), not an install.
4. `startproject` creates a file the tree does not list, or the tree needs a file it does not list.
5. ruff, mypy or a test fails and you cannot explain why in one sentence.
6. You want to add a model, split settings, create `contracts.py`, write the import-graph test, or add any logic. Those are stages 2 and 3.
7. `AGENTS.md` or `docs/contracts-en.md` seems to disagree with this file.

## Report

Your §12 block first, filled from pasted output. Then one last line, exactly this shape:

`STAGE 1 DONE | py 3.14.11 | django 5.2.20 | pytest 6 passed | ruff clean | mypy clean | check clean | 19 files | blocked: none`

If you stopped: `STAGE 1 BLOCKED | <one sentence>`.
