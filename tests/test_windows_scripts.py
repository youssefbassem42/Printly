from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def _read(name: str) -> str:
    return (SCRIPTS / name).read_text(encoding="utf-8")


def test_install_tasks_uses_schtasks_and_utf8_without_scheduledtasks_cmdlets() -> None:
    script = _read("install_tasks.ps1")
    lowered = script.lower()
    assert "schtasks.exe" in script
    assert "/create" in lowered
    assert "/f" in lowered
    assert '/tn "printshop-app"' in lowered
    assert '/tn "printshop-backup"' in lowered
    assert "/sc onlogon" in lowered
    assert "/sc daily" in lowered
    assert "/st 23:30" in lowered
    for forbidden in (
        "new-scheduledtaskaction",
        "new-scheduledtasktrigger",
        "new-scheduledtasksettingsset",
        "register-scheduledtask",
    ):
        assert forbidden not in lowered


def test_run_uses_dotnet_webclient_instead_of_invoke_webrequest() -> None:
    script = _read("run.ps1")
    assert "Invoke-WebRequest" not in script
    assert "System.Net.WebClient" in script
    assert "DownloadData" in script


def test_task_and_run_scripts_set_utf8_console_output() -> None:
    for name in ("install_tasks.ps1", "run.ps1"):
        script = _read(name)
        assert "[Console]::OutputEncoding" in script
        assert "UTF8Encoding" in script
        assert "chcp.com 65001" in script


def test_scripts_avoid_powershell_2_incompatible_pscriptroot() -> None:
    for path in sorted(SCRIPTS.glob("*.ps1")):
        assert "$PSScriptRoot" not in path.read_text(encoding="utf-8"), path
