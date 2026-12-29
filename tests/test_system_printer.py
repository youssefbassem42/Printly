from pathlib import Path

import pytest

from shop.adapters import printing


def test_windows_print_uses_system_print_handler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = tmp_path / "print.pdf"
    pdf.write_bytes(b"%PDF")
    calls: list[tuple[str, str]] = []

    def fake_startfile(path: str, verb: str) -> None:
        calls.append((path, verb))

    monkeypatch.setattr(printing, "_is_windows", lambda: True)
    monkeypatch.setattr("shop.adapters.printing.os.startfile", fake_startfile, raising=False)
    printing.send_to_default_printer(pdf)
    assert calls == [(str(pdf), "print")]


def test_unavailable_print_handler_raises_adapter_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = tmp_path / "print.pdf"
    pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(printing, "_is_windows", lambda: False)
    monkeypatch.setattr("shop.adapters.printing.shutil.which", lambda command: None)
    assert printing.printing_available() is False
    with pytest.raises(printing.PrinterUnavailable):
        printing.send_to_default_printer(pdf)


def test_missing_print_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        printing.send_to_default_printer(tmp_path / "missing.pdf")
