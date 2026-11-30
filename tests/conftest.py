import json
from pathlib import Path

import pytest

from agentloop.runtime import AgentLoop


@pytest.fixture
def case():
    directory = Path(__file__).resolve().parents[1] / "benchmarks/cases/ordinary_02"
    fixture = json.loads((directory / "case.json").read_text("utf-8"))
    fixture["paths"] = [directory / "inputs" / name for name in fixture["inputs"]]
    return fixture


@pytest.fixture
def app(tmp_path):
    instance = AgentLoop(tmp_path / "home")
    yield instance
    instance.registry.close()
