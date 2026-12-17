"""Shared fixtures. All data is synthetic and generated at test time."""

from __future__ import annotations

from pathlib import Path

import pytest

from computefirst import config


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Each test gets its own cache/artifact home and a single allowed root: tmp_path."""
    monkeypatch.setenv("COMPUTEFIRST_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("COMPUTEFIRST_ROOTS", str(tmp_path))
    monkeypatch.delenv("COMPUTEFIRST_CACHE", raising=False)
    monkeypatch.setattr(config, "MAX_OUTPUT_CHARS", 20000)
    monkeypatch.setattr(config, "OP_TIMEOUT_S", 30.0)
    monkeypatch.setattr(config, "MAX_FILE_BYTES", 200 * 1024 * 1024)
    monkeypatch.setattr(config, "MAX_ZIP_UNCOMPRESSED", 500 * 1024 * 1024)
    return tmp_path


@pytest.fixture
def root(isolated_env) -> Path:
    return isolated_env


@pytest.fixture
def sample_csv(root) -> Path:
    """Spaced file name; one duplicate row; one missing value."""
    path = root / "sales data.csv"
    path.write_text(
        "id,cat,value,score\n1,a,10.5,3\n2,a,20,4\n3,b,30,5\n4,b,,2\n2,a,20,4\n",
        encoding="utf-8",
    )
    return path
