"""Writes real API responses to frontend/src/test/fixtures/v2.json, so UI tests use the actual contract."""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
tmp = tempfile.mkdtemp()
os.environ.update(DATABASE_URL=f"sqlite:///{tmp}/a.db", CHROMA_DIR=f"{tmp}/c", EMBEDDING_PROVIDER="hash", LLM_PROVIDER="mock", CONNECTOR_BACKOFF_S="0")
sys.path.insert(0, str(ROOT / "backend"))
from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402

out = {}
with TestClient(create_app()) as c:
    def get(path: str) -> dict:
        r = c.get(f"/api/v2{path}")
        r.raise_for_status()
        out[path.split("?")[0]] = r.json()
        return r.json()

    c.post("/api/v2/demo/ecommerce").raise_for_status()
    p = c.post("/api/v2/campaigns", json={"name": "Pending campaign", "profile_key": "ecommerce", "seed": 7}).json()
    r = c.post(f"/api/v2/campaigns/{p['id']}/rounds", json={}).json()
    for s in ("analyze", "propose"):
        c.post(f"/api/v2/rounds/{r['id']}/{s}").raise_for_status()
    get("/campaigns")
    for cid in (1, 2):
        for t in get(f"/campaigns/{cid}")["timeline"]:
            if cid == 2 or t["round_number"] in (1, 3, 5):
                get(f"/rounds/{t['id']}")
    for path in ("/campaigns/1/compare?a=0&b=5", "/campaigns/1/report?kind=executive", "/simulation/1/truth", "/profiles", "/dsp/connections", "/dsp/platforms", "/governance", "/audit?limit=5", "/learning", "/benchmark"):
        get(path)
f = ROOT / "frontend" / "src" / "test" / "fixtures" / "v2.json"
f.write_text(json.dumps(out, separators=(",", ":")))
print(f, f.stat().st_size // 1024, "KB")
