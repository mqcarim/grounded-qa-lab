from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import settings

from gqlab.experiment import Lab

settings.register_profile("repro", derandomize=True, max_examples=150, deadline=None)
settings.load_profile("repro")

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def lab() -> Lab:
    return Lab(ROOT / "data", ROOT / "acceptance.yaml")


@pytest.fixture(scope="session")
def dev_lab() -> Lab:
    return Lab(ROOT / "data", ROOT / "acceptance.yaml", split="dev")
