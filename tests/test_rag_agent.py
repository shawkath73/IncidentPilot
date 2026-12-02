import json

import pytest

from app.agent import LLMPlanner, PlanError, RulePlanner, build_prompt, parse_plan
from app.knowledge import DOC_IDS, DOCS
from app.rag import HashEmbedder, KnowledgeBase, MemoryStore, keyword_search
from app.scanner import Finding

FINDING = Finding("s3_versioning:b", "s3_versioning", "b", "b", "low", "t", "d")


def test_documents_have_unique_ids():
    assert len(DOC_IDS) == len(DOCS) == 25


def test_hash_embedder_is_deterministic_and_normalized():
    emb = HashEmbedder()
    a, b = emb.embed(["bucket versioning"]), emb.embed(["bucket versioning"])
    assert a == b
    assert sum(x * x for x in a[0]) == pytest.approx(1.0)


def test_knowledge_base_returns_the_relevant_runbook_first():
    kb = KnowledgeBase(DOCS, HashEmbedder(), MemoryStore())
    kb.build()
    top = kb.search("security group allows port 3389 from the internet remote desktop", k=2)
    assert top[0]["id"] in {"runbook-sg-open-rdp", "postmortem-rdp-ransomware"}


def test_keyword_baseline_misses_a_paraphrase_without_shared_words():
    assert keyword_search(DOCS, "zzzz qqqq") == []


def test_parse_plan_accepts_fenced_json_and_rejects_bad_output():
    ok = parse_plan('```json\n{"tool":"enable_s3_versioning","args":{"resource":"b"},"reason":"x"}\n```')
    assert ok.tool == "enable_s3_versioning"
    for bad in ["not json", '{"tool":"rm_rf","args":{}}', '{"tool":"enable_s3_versioning","args":"b"}']:
        with pytest.raises(PlanError):
            parse_plan(bad)


def test_prompt_contains_finding_tools_and_documents():
    prompt = build_prompt(FINDING, [{"id": "d1", "title": "T", "body": "B", "score": 1}])
    assert "enable_s3_versioning" in prompt and "[d1] T" in prompt and "FINDING:" in prompt


def test_llm_planner_uses_injected_generate_function():
    reply = json.dumps({"tool": "enable_s3_versioning", "args": {"resource": "b"}, "reason": "ok"})
    assert LLMPlanner(lambda _: reply).plan(FINDING, []).tool == "enable_s3_versioning"


def test_rule_planner_picks_the_mapped_tool():
    assert RulePlanner().plan(FINDING, []).tool == "enable_s3_versioning"


def test_evaluation_queries_reference_real_documents():
    from evaluation.run_eval import QUERIES
    assert all(relevant <= DOC_IDS for _, relevant in QUERIES)


def test_evaluation_runs_offline(tmp_path, monkeypatch):
    import sys

    from evaluation import run_eval
    for var in ("GEMINI_API_KEY", "DATABASE_URL"):
        monkeypatch.delenv(var, raising=False)
    out = tmp_path / "eval.json"
    monkeypatch.setattr(sys, "argv", ["run_eval", "--out", str(out)])
    run_eval.main()
    data = json.loads(out.read_text())
    assert data["remediation"]["with_retrieval"]["findings"] == 9
    assert data["remediation"]["with_retrieval"]["resolved"] == 9  # rules planner is policy-blind
    assert data["remediation"]["with_retrieval"]["correct_action"] == 8  # misses the public-site exception
