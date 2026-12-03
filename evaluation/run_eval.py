"""Measure retrieval quality and remediation correctness.

    python -m evaluation.run_eval                 # offline: rule planner + word-matching embedder
    GEMINI_API_KEY=... python -m evaluation.run_eval   # real embeddings and LLM planner

Offline results only exercise the plumbing. Quote numbers only from a run with a real key,
and report the mode printed at the top of the output.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from app import scanner, tools
from app.agent import RULE_FOR_CHECK, build_planner
from app.config import Settings
from app.knowledge import DOC_IDS, DOCS
from app.rag import KnowledgeBase, MemoryStore, build_embedder, keyword_search
from app.sandbox import Sandbox

# (query, relevant document ids). Queries avoid copying document wording on purpose.
QUERIES: list[tuple[str, set[str]]] = [
    ("customer files in a storage bucket can be downloaded by anyone without logging in",
     {"runbook-s3-public-access", "postmortem-s3-customer-data-leak"}),
    ("how do we stop a bucket from being readable by the whole internet",
     {"runbook-s3-public-access", "postmortem-s3-customer-data-leak"}),
    ("is the marketing website bucket allowed to stay public", {"policy-public-assets-exception"}),
    ("data at rest in the bucket is not protected by encryption",
     {"runbook-s3-default-encryption", "postmortem-unencrypted-backup-audit-finding"}),
    ("an auditor flagged our backups for missing encryption",
     {"postmortem-unencrypted-backup-audit-finding", "runbook-s3-default-encryption"}),
    ("someone deleted files and we cannot get the earlier copies back",
     {"runbook-s3-versioning", "postmortem-accidental-delete-no-versions"}),
    ("an overwritten object is gone forever",
     {"runbook-s3-versioning", "postmortem-accidental-delete-no-versions"}),
    ("remote login port is reachable from any address on the internet",
     {"runbook-sg-open-ssh", "policy-remote-access", "postmortem-ssh-brute-force"}),
    ("thousands of failed logins from unknown addresses against our servers",
     {"postmortem-ssh-brute-force"}),
    ("who is allowed to connect to servers remotely", {"policy-remote-access"}),
    ("windows remote desktop is exposed publicly",
     {"runbook-sg-open-rdp", "postmortem-rdp-ransomware"}),
    ("attackers encrypted our disks after guessing a password on a remote desktop",
     {"postmortem-rdp-ransomware"}),
    ("firewall rule opens port 22 to 0.0.0.0/0", {"runbook-sg-open-ssh", "policy-remote-access"}),
    ("firewall rule opens port 3389 to 0.0.0.0/0", {"runbook-sg-open-rdp", "policy-remote-access"}),
    ("block public access setting is missing on a bucket", {"runbook-s3-public-access"}),
    ("versioning is switched off on the logs bucket", {"runbook-s3-versioning"}),
    ("default server-side encryption is not configured", {"runbook-s3-default-encryption"}),
    ("database failover took far too long", {"runbook-rds-failover"}),
    ("lambda function keeps hitting its time limit", {"runbook-lambda-timeouts"}),
    ("old credentials need to be rotated", {"runbook-iam-access-key-rotation"}),
]

PAUSE = 0.0  # seconds to wait between model calls (set with --pause)

EXPECTED_EXCEPTIONS = {("s3_public_access", "acme-public-assets"): "escalate_to_human"}


def expected_tool(finding: scanner.Finding) -> str:
    return EXPECTED_EXCEPTIONS.get((finding.check, finding.label), RULE_FOR_CHECK[finding.check])


def retrieval_metrics(rank_fn) -> dict:
    hit1 = hit3 = rr = 0.0
    for query, relevant in QUERIES:
        ranked = rank_fn(query)
        time.sleep(PAUSE)
        ids = [r for r in ranked if r in DOC_IDS]
        hit1 += bool(ids[:1] and ids[0] in relevant)
        hit3 += any(i in relevant for i in ids[:3])
        rr += next((1 / (n + 1) for n, i in enumerate(ids) if i in relevant), 0.0)
    n = len(QUERIES)
    return {"hit@1": round(hit1 / n, 3), "hit@3": round(hit3 / n, 3), "mrr": round(rr / n, 3)}


def run_remediation(settings: Settings, kb: KnowledgeBase | None) -> dict:
    sandbox, planner = Sandbox(), build_planner(settings)
    sandbox.start()
    try:
        correct = resolved = errors = total = 0
        details = []
        for finding in scanner.scan(sandbox):
            total += 1
            time.sleep(PAUSE)
            want = expected_tool(finding)
            time.sleep(float(os.getenv("EVAL_DELAY_SECONDS", "2")))  # stay under free-tier rate limits
            docs = kb.search(f"{finding.title}. {finding.detail}", k=4) if kb else []
            try:
                plan = planner.plan(finding, docs)
                tools.validate(finding, plan.tool, plan.args)
            except Exception as exc:  # noqa: BLE001 - count any planner failure as an error
                errors += 1
                details.append({"finding": f"{finding.check}:{finding.label}", "expected": want,
                                "chosen": None, "error": f"{type(exc).__name__}: {exc}"[:300]})
                continue
            correct += plan.tool == want
            _, changed = tools.execute(sandbox, finding, plan.tool, plan.args)
            ok = bool(changed and scanner.is_compliant(sandbox, finding))
            resolved += ok
            details.append({"finding": f"{finding.check}:{finding.label}", "expected": want,
                            "chosen": plan.tool, "correct": plan.tool == want, "resolved": ok})
        return {"findings": total, "correct_action": correct, "resolved": resolved,
                "planner_errors": errors, "details": details}
    finally:
        sandbox.stop()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="results/eval.json")
    parser.add_argument("--pause", type=float, default=0.0,
                        help="seconds to wait between model calls (use 4 if you hit rate limits)")
    args = parser.parse_args()
    global PAUSE
    PAUSE = args.pause
    settings = Settings.from_env()
    embedder = build_embedder(settings)
    kb = KnowledgeBase(DOCS, embedder, MemoryStore())
    kb.build()

    result = {
        "mode": {"planner": settings.planner_mode, "embedder": embedder.model},
        "queries": len(QUERIES),
        "retrieval": {
            "keyword_baseline": retrieval_metrics(lambda q: [d.id for d in keyword_search(DOCS, q, 3)]),
            "vector_search": retrieval_metrics(lambda q: [h["id"] for h in kb.search(q, 3)]),
        },
        "remediation": {
            "without_retrieval": run_remediation(settings, None),
            "with_retrieval": run_remediation(settings, kb),
        },
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    if settings.planner_mode == "rules" or embedder.model.startswith("hash"):
        print("\nNOTE: offline mode (no Gemini key). These numbers do not measure semantic retrieval "
              "or LLM quality; do not quote them.")


if __name__ == "__main__":
    main()
