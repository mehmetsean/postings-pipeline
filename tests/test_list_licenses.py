import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_script_lists_the_jsonschema_dependencies() -> None:
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "list_licenses.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    lines = done.stdout.splitlines()
    names = [line.split(" ")[0] for line in lines]
    for name in ["attrs", "referencing", "jsonschema-specifications", "rpds-py"]:
        assert name in names
    assert "typing-extensions" in names
    assert len(names) == len(set(names))
    assert all(not line.endswith(" unknown") for line in lines)


def test_every_listed_package_is_in_the_notices() -> None:
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "list_licenses.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    names = [line.split(" ")[0] for line in done.stdout.splitlines()]
    assert names
    for name in names:
        assert name in notices


def test_runtime_pins_match_the_notices() -> None:
    import tomllib

    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    pins = data["project"]["dependencies"]
    assert pins
    for pin in pins:
        name, version = pin.split("==")
        assert f"{name} (pinned {version})" in notices
        assert f"- {name} {version}:" in notices
