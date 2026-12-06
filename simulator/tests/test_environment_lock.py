"""scripts/freeze_environment.py and the committed environment.lock.txt (A11)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

import freeze_environment as fe


def test_closure_follows_installed_requirements() -> None:
    found = fe.closure(["pytest"])
    assert {"pytest", "pluggy", "iniconfig"} <= set(found)
    assert "pandapower" not in found
    assert all(re.fullmatch(r"\d[\w.!+-]*", v) for v in found.values())


def test_closure_names_a_missing_package() -> None:
    with pytest.raises(RuntimeError, match="not-a-real-package-xyz"):
        fe.closure(["not-a-real-package-xyz>=1"])


def test_declared_requirements_rejects_unknown_extra() -> None:
    with pytest.raises(ValueError, match="nope"):
        fe.declared_requirements(REPO / "simulator" / "pyproject.toml", ("nope",))


def test_declared_requirements_falls_back_to_tomli(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("tomli")
    pyproject = REPO / "simulator" / "pyproject.toml"
    expected = fe.declared_requirements(pyproject, ("dev",))
    monkeypatch.setitem(sys.modules, "tomllib", None)  # `import tomllib` now raises, as on Python 3.10
    assert fe.declared_requirements(pyproject, ("dev",)) == expected


def test_render_is_sorted_pinned_and_without_paths() -> None:
    text = fe.render({"zeta": "1.0", "alpha": "2.1.3", fe.OWN_PACKAGE: "0.1.0"}, ("dev",))
    lines = [ln for ln in text.splitlines() if not ln.startswith("#")]
    assert lines == ["alpha==2.1.3", "zeta==1.0"]
    assert "\\" not in text and "file:" not in text and text.endswith("\n")


def test_render_says_plainly_whether_torch_is_pinned() -> None:
    absent = fe.render({"alpha": "1.0"}, ("dev",))
    assert "torch is NOT pinned" in absent and "torch==" not in absent
    present = fe.render({"alpha": "1.0", "torch": "2.4.0+cpu"}, ("dev",))
    assert "torch is pinned" in present and "torch==2.4.0+cpu" in present
    assert "NOT pinned" not in present


def test_committed_environment_lock_header_matches_its_torch_pin() -> None:
    text = (REPO / "environment.lock.txt").read_bytes().decode("utf-8")
    pinned = any(ln.startswith("torch==") for ln in text.splitlines())
    assert pinned == ("torch is pinned" in text) and pinned != ("torch is NOT pinned" in text)


def test_committed_environment_lock_is_pinned_and_covers_the_core() -> None:
    text = (REPO / "environment.lock.txt").read_bytes().decode("utf-8")
    assert text.isascii()
    pins = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    assert pins and all(re.fullmatch(r"[a-z0-9][a-z0-9.-]*==\d[\w.!+-]*", ln) for ln in pins), pins
    names = {ln.split("==")[0] for ln in pins}
    assert {"pandapower", "numpy", "scipy", "pandas", "pyarrow", "pytest", "simbench"} <= names
    assert "gridsense-sim" not in names
