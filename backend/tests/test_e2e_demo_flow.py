"""End-to-end demo flow through the public API, in the order a user clicks through it (Mock LLM)."""
import time


def test_full_demo_flow(client):
    t0 = time.perf_counter()
    ds = client.post("/api/datasets/demo").json()["dataset"]
    ov = client.get("/api/metrics/overview", params={"dataset_id": ds["id"]}).json()
    assert ds["is_synthetic"] and len(ov["metrics"]) == 11
    load_s = time.perf_counter() - t0
    assert load_s < 5, load_s  # AC-01

    # anomalies -> AI insight for the C03 incident
    anoms = client.get("/api/anomalies", params={"dataset_id": ds["id"], "primary_only": True}).json()["anomalies"]
    c03 = next(a for a in anoms if a["campaign_id"] == "C03")
    b = client.post("/api/insights/generate", json={"anomaly_id": c03["id"]}).json()
    assert b["meta"]["is_mock"] and b["insight"]["validation"]["passed"]

    # human review: approve the explanation and the top recommendation
    assert client.patch(f"/api/ai-items/{b['insight']['id']}", json={"action": "approve"}).status_code == 200
    top = b["recommendations"][0]
    assert client.patch(f"/api/ai-items/{top['id']}", json={"action": "approve"}).status_code == 200

    # knowledge base is searchable
    hits = client.post("/api/kb/search", json={"query": "conversion rate dropped on mobile", "k": 3}).json()["hits"]
    assert hits

    # client report: approved content flows in; finalize after review; export
    rep = client.post("/api/reports", json={"dataset_id": ds["id"], "client_name": "Lumelle Skincare", "campaign_ids": ["C03", "C04"],
                                            "start": "2026-03-04", "end": "2026-03-31"}).json()
    recs = next(s for s in rep["sections"] if s["key"] == "recommendations")["markdown"]
    assert top["text"].splitlines()[0] in recs
    for s in rep["sections"]:
        if s["kind"] == "ai":
            client.patch(f"/api/ai-items/{s['item']['id']}", json={"action": "approve"})
    assert client.post(f"/api/reports/{rep['id']}/finalize").json()["status"] == "final"
    md = client.get(f"/api/reports/{rep['id']}/export").text
    assert "DRAFT" not in md and "Synthetic demo data" in md

    # evaluation run, stored and labelled Mock
    run = client.post("/api/eval/runs", json={"dataset_id": ds["id"]}).json()
    got = client.get(f"/api/eval/runs/{run['id']}").json()
    assert got["status"] == "done" and got["summary"]["is_mock"]
    assert got["summary"]["suites"]["recommendation_validity"]["human_decisions"] >= 1
