"""Import graph structural test.

Enforces the layer import rules from AGENTS.md §3 and stage-2:
- domain: stdlib only (plus shop.contracts)
- application: shop.domain + stdlib (plus shop.contracts), no adapters/interface
- adapters: shop.domain, shop.application, third-party, stdlib (plus shop.contracts), no interface
- interface: anything in shop.*, third-party, stdlib
- contracts: stdlib only

One test function per rule, named for the rule. Failure messages name the offending
file, line number, and imported module.
"""

import ast
import sys
from pathlib import Path

SHOP_ROOT = Path(__file__).resolve().parent.parent / "shop"

# Top-level package names the domain must never import.
DOMAIN_FORBIDDEN = {
    "django",
    "rest_framework",
    "fitz",
    "win32com",
    "win32print",
    "requests",
    "httpx",
    "PIL",
}

STDLIB = frozenset(sys.stdlib_module_names)


def _shop_python_files() -> list[Path]:
    return sorted(p for p in SHOP_ROOT.rglob("*.py") if p.is_file())


def _imported_modules(path: Path) -> list[tuple[str, int]]:
    """Return (full_module_name, line_number) for every import in the file."""
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except (OSError, SyntaxError) as exc:
        raise AssertionError(f"cannot parse {path}: {exc}") from exc

    imports: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((alias.name, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            if node.module is None:
                continue  # relative import like "from . import x"
            imports.append((node.module, node.lineno))
    return imports


def _layer(path: Path) -> str | None:
    parts = path.relative_to(SHOP_ROOT).parts
    if len(parts) > 1 and parts[0] in {"domain", "application", "adapters", "interface"}:
        return parts[0]
    if len(parts) == 1 and parts[0] == "contracts.py":
        return "contracts"
    return None


def _top_level(module: str) -> str:
    return module.split(".")[0]


def _is_stdlib(module: str) -> bool:
    return _top_level(module) in STDLIB


def _is_shop_subpackage(module: str, subpackage: str) -> bool:
    return module == subpackage or module.startswith(subpackage + ".")


def _domain_files() -> list[Path]:
    return [p for p in _shop_python_files() if _layer(p) == "domain"]


def _application_files() -> list[Path]:
    return [p for p in _shop_python_files() if _layer(p) == "application"]


def _adapters_files() -> list[Path]:
    return [p for p in _shop_python_files() if _layer(p) == "adapters"]


def _contracts_files() -> list[Path]:
    return [p for p in _shop_python_files() if _layer(p) == "contracts"]


def test_domain_imports_stdlib_only() -> None:
    for path in _domain_files():
        for module, lineno in _imported_modules(path):
            if _is_stdlib(module) or _is_shop_subpackage(module, "shop.contracts"):
                continue
            raise AssertionError(
                f"{path}:{lineno}: domain imports '{module}'; "
                "domain may import the standard library and shop.contracts only"
            )


def test_domain_forbidden_list() -> None:
    for path in _domain_files():
        for module, lineno in _imported_modules(path):
            top = _top_level(module)
            if top in DOMAIN_FORBIDDEN:
                raise AssertionError(f"{path}:{lineno}: domain imports forbidden module '{module}'")


def test_application_no_adapters_or_interface() -> None:
    for path in _application_files():
        for module, lineno in _imported_modules(path):
            if _is_stdlib(module):
                continue
            if _is_shop_subpackage(module, "shop.domain"):
                continue
            if _is_shop_subpackage(module, "shop.application"):
                continue
            if _is_shop_subpackage(module, "shop.contracts"):
                continue
            raise AssertionError(
                f"{path}:{lineno}: application imports '{module}'; "
                "application may import shop.domain, shop.application, shop.contracts, "
                "and the standard library only"
            )


def test_adapters_no_interface() -> None:
    for path in _adapters_files():
        for module, lineno in _imported_modules(path):
            if _is_stdlib(module):
                continue
            if _is_shop_subpackage(module, "shop.domain"):
                continue
            if _is_shop_subpackage(module, "shop.application"):
                continue
            if _is_shop_subpackage(module, "shop.adapters"):
                continue
            if _is_shop_subpackage(module, "shop.contracts"):
                continue
            if _top_level(module) != "shop":
                continue  # third-party
            raise AssertionError(
                f"{path}:{lineno}: adapters imports '{module}'; "
                "adapters may not import shop.interface"
            )


def test_contracts_imports_stdlib_only() -> None:
    for path in _contracts_files():
        for module, lineno in _imported_modules(path):
            if not _is_stdlib(module):
                raise AssertionError(
                    f"{path}:{lineno}: contracts imports '{module}'; "
                    "contracts may import the standard library only"
                )
