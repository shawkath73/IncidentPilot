import pytest
from fastapi.testclient import TestClient

from app.agent import LLMPlanner, RulePlanner
from app.api import create_app
from app.config import Settings
from app.sandbox import Sandbox

OFFLINE = Settings(planner="rules", embedder="hash", store="memory")


@pytest.fixture
def sandbox():
    sb = Sandbox()
    sb.start()
    yield sb
    sb.stop()


@pytest.fixture
def client():
    with TestClient(create_app(OFFLINE)) as c:
        yield c


def policy_aware_generate(prompt: str) -> str:
    """Stands in for the LLM: follows the retrieved policy, otherwise uses the obvious tool."""
    import json

    finding = json.loads(prompt.split("FINDING:\n")[1].split("\n\n")[0])
    docs = prompt.split("RETRIEVED DOCUMENTS:\n")[1]
    if finding["check"] == "s3_public_access" and "intentionally readable" in docs \
            and finding["label"] in docs:
        tool, reason = "escalate_to_human", "Approved public exception in policy."
    else:
        tool, reason = RulePlanner().plan(type("F", (), finding)(), []).tool, "Standard runbook fix."
    return json.dumps({"tool": tool, "args": {"resource": finding["resource"]}, "reason": reason})


@pytest.fixture
def llm_client():
    with TestClient(create_app(OFFLINE, planner=LLMPlanner(policy_aware_generate))) as c:
        yield c
