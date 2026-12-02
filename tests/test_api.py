def finding_id(client, check, label):
    return next(f["id"] for f in client.get("/api/findings").json()
                if f["check"] == check and f["label"] == label)


def test_health_reports_offline_demo_mode(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["planner"] == "rules"
    assert body["embedder"].startswith("hash")


def test_plan_approve_verify_flow(client):
    fid = finding_id(client, "s3_versioning", "acme-app-logs")
    planned = client.post(f"/api/findings/{fid}/plan").json()
    assert planned["status"] == "planned" and planned["plan"]["tool"] == "enable_s3_versioning"
    assert planned["sources"]
    done = client.post(f"/api/findings/{fid}/approve").json()
    assert done["status"] == "resolved"
    assert all(f["id"] != fid for f in client.get("/api/findings").json())
    events = [a["event"] for a in client.get("/api/audit").json()]
    assert {"planned", "approved", "verified"} <= set(events)


def test_cannot_approve_before_planning_or_unknown_finding(client):
    fid = finding_id(client, "s3_versioning", "acme-app-logs")
    assert client.post(f"/api/findings/{fid}/approve").status_code == 409
    assert client.post("/api/findings/nope:nothing/plan").status_code == 404


def test_cannot_plan_a_finding_that_is_already_resolved(client):
    fid = finding_id(client, "s3_versioning", "acme-app-logs")
    client.post(f"/api/findings/{fid}/plan")
    client.post(f"/api/findings/{fid}/approve")
    assert client.post(f"/api/findings/{fid}/plan").status_code == 409


def test_rule_planner_is_policy_blind_and_would_block_the_public_site(client):
    fid = finding_id(client, "s3_public_access", "acme-public-assets")
    assert client.post(f"/api/findings/{fid}/plan").json()["plan"]["tool"] == "block_s3_public_access"


def test_policy_aware_planner_escalates_the_approved_public_bucket(llm_client):
    fid = finding_id(llm_client, "s3_public_access", "acme-public-assets")
    planned = llm_client.post(f"/api/findings/{fid}/plan").json()
    assert planned["plan"]["tool"] == "escalate_to_human"
    done = llm_client.post(f"/api/findings/{fid}/approve").json()
    assert done["status"] == "escalated"
    assert any(f["id"] == fid for f in llm_client.get("/api/findings").json())  # still open


def test_reset_restores_seeded_problems(client):
    fid = finding_id(client, "s3_versioning", "acme-app-logs")
    client.post(f"/api/findings/{fid}/plan")
    client.post(f"/api/findings/{fid}/approve")
    client.post("/api/sandbox/reset")
    assert any(f["check"] == "s3_versioning" and f["label"] == "acme-app-logs"
               for f in client.get("/api/findings").json())
    assert client.get("/api/incidents").json() == []


def test_search_validates_input_and_returns_hits(client):
    assert client.get("/api/search?q=ab").status_code == 422
    assert client.get("/api/search?q=public bucket readable by anyone").json()


def test_ui_is_served(client):
    assert "IncidentPilot" in client.get("/").text
