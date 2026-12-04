"""Shared setup of the quality loop's tests.

``tests/conftest.py`` guards the network, and the live Copilot adapter, for a test module that
imports one of ``signal_guard.GUARDED``; it reads the module's own imports, so a module that gets
Signal only through ``harness`` would run unguarded. ``harness`` is therefore added to that list
here, which guards more modules and none fewer.
"""

import shutil
from pathlib import Path

import pytest
import signal_guard
from signal_app import PAGE

signal_guard.GUARDED = (*signal_guard.GUARDED, "harness")
PUBLIC = Path(__file__).resolve().parents[2] / "web" / "public"


@pytest.fixture
def web(tmp_path: Path) -> Path:
    """A one-page stand-in for the React build, for tests that read no script or style: a journey
    that draws the application gives the harness the built bundle instead."""
    folder = tmp_path / "web"
    folder.mkdir()
    (folder / "index.html").write_text(PAGE, encoding="utf-8")
    # The application's own sign-in page, which the build copies from here unchanged.
    shutil.copyfile(PUBLIC / "sign-in.html", folder / "sign-in.html")
    return folder
