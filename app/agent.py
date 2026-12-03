"""Planners: turn a finding plus retrieved documents into one allowlisted action."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass

from .config import Settings
from .retry import call_with_retries
from .scanner import Finding
from .tools import TOOLS, catalog


class PlanError(Exception):
    """The planner returned something unusable."""


@dataclass(frozen=True)
class Plan:
    tool: str
    args: dict
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


RULE_FOR_CHECK = {
    "s3_public_access": "block_s3_public_access",
    "s3_encryption": "enable_s3_encryption",
    "s3_versioning": "enable_s3_versioning",
    "sg_open_ssh": "revoke_open_ingress",
    "sg_open_rdp": "revoke_open_ingress",
}


class RulePlanner:
    """Fixed mapping from check to tool. No AI and no policy awareness: the evaluation baseline."""

    name = "rules"

    def plan(self, finding: Finding, docs: list[dict]) -> Plan:
        return Plan(RULE_FOR_CHECK[finding.check], {"resource": finding.resource},
                    "Fixed rule for this check type (no documents consulted).")


SYSTEM = (
    "You are a cloud incident responder working in a sandbox AWS account. Choose exactly ONE tool "
    "to handle the finding. Use only the finding and the retrieved documents. If a retrieved policy "
    "says the resource is an approved exception, or you are unsure, choose escalate_to_human. "
    "Reply with JSON only: {\"tool\": string, \"args\": {\"resource\": string}, \"reason\": string}. "
    "The resource must be copied exactly from the finding."
)


def build_prompt(finding: Finding, docs: list[dict]) -> str:
    sources = "\n\n".join(f"[{d['id']}] {d['title']}\n{d['body']}" for d in docs) or \
        "No documents were retrieved."
    tools = "\n".join(f"- {t['name']}: {t['description']}" for t in catalog())
    return (f"{SYSTEM}\n\nTOOLS:\n{tools}\n\nFINDING:\n{json.dumps(finding.to_dict())}\n\n"
            f"RETRIEVED DOCUMENTS:\n{sources}\n")


def parse_plan(text: str) -> Plan:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise PlanError(f"Planner did not return valid JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("tool") not in TOOLS:
        raise PlanError("Planner chose a tool that is not in the allowlist.")
    args = data.get("args")
    if not isinstance(args, dict):
        raise PlanError("Planner arguments must be an object.")
    return Plan(data["tool"], args, str(data.get("reason", ""))[:500])


class LLMPlanner:
    name = "gemini"

    def __init__(self, generate: Callable[[str], str]) -> None:
        self.generate = generate

    def plan(self, finding: Finding, docs: list[dict]) -> Plan:
        return parse_plan(self.generate(build_prompt(finding, docs)))


def gemini_generate(settings: Settings) -> Callable[[str], str]:
    client = None

    def generate(prompt: str) -> str:
        nonlocal client
        from google import genai
        from google.genai import types

        if client is None:
            client = genai.Client(api_key=settings.gemini_api_key)
        resp = call_with_retries(lambda: client.models.generate_content(
            model=settings.gemini_model, contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0)))
        return resp.text or ""

    return generate


def build_planner(settings: Settings):
    if settings.planner_mode == "gemini":
        return LLMPlanner(gemini_generate(settings))
    return RulePlanner()
