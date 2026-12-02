"""Incident workflow: scan -> retrieve -> plan -> human approval -> apply -> verify -> audit."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from . import scanner, tools
from .agent import PlanError
from .config import Settings
from .sandbox import Sandbox


class ServiceError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class RateLimiter:
    """Caps model-backed calls per hour so a public demo cannot run up a bill."""

    def __init__(self, limit: int, window: float = 3600.0) -> None:
        self.limit, self.window, self.calls = limit, window, []

    def check(self) -> None:
        now = time.monotonic()
        self.calls = [t for t in self.calls if now - t < self.window]
        if len(self.calls) >= self.limit:
            raise ServiceError(429, "Demo rate limit reached. Please try again later.")
        self.calls.append(now)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class IncidentService:
    def __init__(self, sandbox: Sandbox, kb, planner, settings: Settings, max_per_hour: int = 60) -> None:
        self.sb, self.kb, self.planner, self.settings = sandbox, kb, planner, settings
        self.limiter = RateLimiter(max_per_hour)
        self.incidents: dict[str, dict] = {}
        self.audit: list[dict] = []

    # ---- helpers ---------------------------------------------------------
    def modes(self) -> dict:
        return {"planner": self.planner.name, "embedder": self.kb.embedder.model,
                "store": self.settings.store_mode, "sandbox": "moto (simulated AWS)"}

    def _log(self, event: str, finding_id: str | None = None, detail: str = "") -> None:
        self.audit.append({"time": _now(), "event": event, "finding": finding_id, "detail": detail})

    def _find(self, finding_id: str) -> scanner.Finding:
        for finding in scanner.scan(self.sb):
            if finding.id == finding_id:
                return finding
        if finding_id in self.incidents and self.incidents[finding_id]["status"] == "resolved":
            raise ServiceError(409, "This finding is already resolved.")
        raise ServiceError(404, "Finding not found.")

    # ---- workflow --------------------------------------------------------
    def list_findings(self) -> list[dict]:
        with self.sb.lock:
            return [{**f.to_dict(), "incident": self.incidents.get(f.id)} for f in scanner.scan(self.sb)]

    def search(self, query: str) -> list[dict]:
        self.limiter.check()
        return self.kb.search(query, k=4)

    def plan(self, finding_id: str) -> dict:
        with self.sb.lock:
            finding = self._find(finding_id)
            self.limiter.check()
            incident = {"finding": finding.to_dict(), "status": "planning", "plan": None,
                        "sources": [], "result": None, "error": None, "updated": _now()}
            try:
                query = f"{finding.title}. {finding.detail}"
                incident["sources"] = self.kb.search(query, k=4)
            except Exception as exc:  # noqa: BLE001 - continue without documents, but say so
                incident["error"] = f"Retrieval failed ({exc}); planning without documents."
                self._log("retrieval_failed", finding_id, str(exc))
            try:
                plan = self.planner.plan(finding, incident["sources"])
                tools.validate(finding, plan.tool, plan.args)
                incident["plan"], incident["status"] = plan.to_dict(), "planned"
                self._log("planned", finding_id, f"{plan.tool}: {plan.reason}")
            except (PlanError, tools.ToolError) as exc:
                incident["status"], incident["error"] = "plan_failed", str(exc)
                self._log("plan_rejected", finding_id, str(exc))
            except Exception as exc:  # noqa: BLE001 - provider outage, bad key, network
                incident["status"], incident["error"] = "plan_failed", f"Planner error: {exc}"
                self._log("plan_error", finding_id, str(exc))
            incident["updated"] = _now()
            self.incidents[finding_id] = incident
            return incident

    def approve(self, finding_id: str) -> dict:
        with self.sb.lock:
            incident = self.incidents.get(finding_id)
            if incident is None or incident["status"] != "planned":
                raise ServiceError(409, "Plan this finding first; only a planned action can be approved.")
            finding = self._find(finding_id)
            plan = incident["plan"]
            self._log("approved", finding_id, plan["tool"])
            try:
                summary, changed = tools.execute(self.sb, finding, plan["tool"], plan["args"])
            except tools.ToolError as exc:
                incident["status"], incident["error"] = "failed", str(exc)
                self._log("apply_rejected", finding_id, str(exc))
            else:
                incident["result"] = summary
                if not changed:
                    incident["status"] = "escalated"
                    self._log("escalated", finding_id, summary)
                elif scanner.is_compliant(self.sb, finding):
                    incident["status"] = "resolved"
                    self._log("verified", finding_id, "Re-scan passed.")
                else:
                    incident["status"] = "failed"
                    incident["error"] = "Re-scan still reports the problem."
                    self._log("verification_failed", finding_id, summary)
            incident["updated"] = _now()
            return incident

    def reset(self) -> None:
        with self.sb.lock:
            self.sb.reset()
            self.incidents.clear()
            self._log("sandbox_reset")
