# Stage 2 of 5: layers, contracts, wiring

`AGENTS.md` and `docs/contracts-en.md` are in force and already read. This file adds only what stage 2 needs. It repeats no rule and relaxes none. If it appears to contradict `AGENTS.md`, stop and ask (AGENTS.md §11).

Numbering: this is still the bootstrap half of architecture phase 0. Print `phase: 0` and `stage: 2 of 5` in your PLAN block.

Outcome: the four layers exist as real packages with their boundaries enforced by a test that fails when a boundary breaks, `shop/contracts.py` exists, the settings are split, there is one abstract base model, and there is no business logic anywhere. Stage 3 fills the domain.

## Decisions already made, do not choose

| Thing | Decision |
|---|---|
| settings | `config/settings/` package: `base.py`, `local.py`. `manage.py` and `wsgi.py` use `config.settings.local`. `local.py` starts with `from .base import *` and sets `DEBUG = True`. No `prod.py` yet. |
| contracts | `shop/contracts.py` holds only the seven frozen version strings from `docs/contracts-en.md` §F, as module constants with the exact names and values the extract gives. No dataclasses, no logic. |
| dataclasses | the imposition dataclasses go in `shop/domain/imposition.py` in stage 3, not here. |
| base model | `shop/adapters/db/models.py`, `class BaseModel(models.Model)` with `created_at` and `updated_at` (both `DateTimeField(auto_now_add=True)` / `auto_now=True`), `abstract = True`, and `Meta.ordering = ["-created_at"]`. Nothing subclasses it yet. |
| app config | `shop/apps.py` unchanged from stage 1. |
| migrations | none this stage. `makemigrations --check` must report no changes because the base model is abstract. |
| tests | no empty test files. `tests/test_import_graph.py` is the structural test and every forbidden edge is its own test case, named after the rule it enforces. |
| imports | every layer package gets `__init__.py` with a docstring naming exactly what that layer may import. The docstring is documentation; the test is enforcement. |

## The four layers and what each may import

| Layer | May import |
|---|---|
| `shop/domain/` | the standard library only. Nothing else, ever. |
| `shop/application/` | `shop.domain`, the standard library |
| `shop/adapters/` | `shop.domain`, `shop.application`, third-party packages, the standard library |
| `shop/interface/` | anything in `shop.*`, third-party packages, the standard library |

`shop/contracts.py` may be imported by any layer; it imports the standard library only.

## Steps

### 1. Split the settings

Create `config/settings/base.py` by moving the contents of `config/settings.py`, then delete `config/settings.py`. Create `config/settings/local.py`:

```
from .base import *  # noqa: F403

DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
```

Point `manage.py` and `config/wsgi.py` at `config.settings.local`.

### 2. Write `shop/contracts.py`

Open `docs/contracts-en.md` §F. Copy each version string exactly, as a module-level constant, with the name the extract uses. Add a module docstring saying these are frozen, that changing one is a contract change, and pointing at the extract. Do not invent a name or a value that is not in the extract. If §F lists something you cannot find, stop (§11).

### 3. Layer packages

Create `shop/domain/__init__.py`, `shop/application/__init__.py`, `shop/adapters/__init__.py`, `shop/adapters/db/__init__.py`, `shop/interface/__init__.py`. Each `__init__.py` gets a one-line docstring naming what it may import, per the table above. No code in any of them.

### 4. The base model

`shop/adapters/db/models.py` as specified above, with a module docstring noting that all future models inherit it and that domain code never imports it.

### 5. The import-graph test

`tests/test_import_graph.py`. Parse every `.py` under `shop/` with `ast`, collect each module's top-level `import` and `from ... import` targets, and assert the rules in the table above. Requirements:

- One test function per rule, named for the rule, so a failure tells you which boundary broke and where. At minimum: domain imports stdlib only; application does not import adapters or interface; adapters do not import interface; nothing imports `shop.contracts` in a way that pulls a third party.
- The failure message must name the offending file, the line number, and the module that was imported.
- A forbidden list for the domain, matched on the top-level package name: `django`, `rest_framework`, `fitz`, `win32com`, `win32print`, `requests`, `httpx`, `PIL`. The domain may import `dataclasses`, `decimal`, `enum`, `typing`, `math` and the rest of the standard library freely.
- Skip nothing silently. If a file cannot be parsed, the test fails.

### 6. Prove the test can fail

This step is not optional and is not a formality:

1. Add `import django  # noqa` to `shop/domain/__init__.py`.
2. Run `python -m pytest tests/test_import_graph.py -q`.
3. Confirm it fails, and that the message names `shop/domain/__init__.py` and `django`.
4. Remove the line.
5. Run it again and confirm it passes.

Paste both outputs in your report. A structural test that has never been seen to fail is not a test.

## Acceptance

Run these and paste the output of each:

```
python -m pytest -q
python -m pytest tests/test_import_graph.py -q
ruff check .
mypy .
python manage.py check
python manage.py makemigrations --check --dry-run
python -c "import shop.contracts as c; print(len([n for n in dir(c) if not n.startswith('_')]))"
git status --short
```

The `contracts` count must equal the number of version strings in §F.

## You are done when

1. `config/settings.py` no longer exists and the split files do.
2. `shop/contracts.py` exists with the §F constants and nothing else.
3. The four layer packages exist with their docstrings.
4. `BaseModel` exists, is abstract, and no model inherits it yet.
5. `tests/test_import_graph.py` passes, and you have shown it failing in step 6.
6. `pytest -q` is green, `ruff check .` and `mypy .` are clean.
7. `makemigrations --check` reports no changes.
8. `git status --short` lists only the files this stage was supposed to create, change or delete.

## Stop and ask if

- §F in the extract does not give you a name or a value you need.
- A rule in the table above cannot be expressed as an assertion on the parsed tree without special-casing a file.
- Something in stage 1 turns out to be wrong in a way this stage would have to work around.
- You find yourself wanting to add a dependency to parse the tree.
- Anything here asks you to write business logic. It does not, and if it seems to, you have misread the stage.

## Report shape

One line:

`STAGE 2 DONE | layers 4 | import rules <n> | contracts <n> | tests <n> | not verified: <none or what>`

Then, on separate lines: the two import-graph outputs from step 6, and anything you noticed and did not fix.
