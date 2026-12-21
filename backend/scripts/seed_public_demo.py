"""Builds the database that every visitor of the public demo starts from. Runs while the image is built.

python scripts/seed_public_demo.py OUT_DIR    -> OUT_DIR/template.db, OUT_DIR/chroma
"""
import os
import shutil
import sqlite3
import sys
from pathlib import Path

out = Path(sys.argv[1]).resolve()
work = out / "build"
shutil.rmtree(work, ignore_errors=True)
work.mkdir(parents=True)
os.environ.update(DATABASE_URL=f"sqlite:///{work / 'seed.db'}", CHROMA_DIR=str(out / "chroma"), EMBEDDING_PROVIDER="hash", LLM_PROVIDER="mock", LLM_API_KEY="", CONNECTOR_BACKOFF_S="0", PUBLIC_DEMO="false")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402

with TestClient(create_app()) as c:
    def call(method: str, path: str, **kw):  # noqa: ANN003, ANN202
        r = c.request(method, f"/api{path}", **kw)
        r.raise_for_status()
        return r.json()

    ds = call("POST", "/datasets/demo")["dataset"]["id"]
    if not call("GET", f"/anomalies?dataset_id={ds}")["anomalies"]:
        call("POST", "/anomalies/detect", json={"dataset_id": ds})
    for a in [a for a in call("GET", f"/anomalies?dataset_id={ds}")["anomalies"] if a["is_primary"]]:
        call("POST", "/insights/generate", json={"anomaly_id": a["id"]})
    call("POST", "/eval/runs", json={"dataset_id": ds})      # background task: finished when the call returns
    runs = call("GET", "/eval/runs")
    assert runs[0]["status"] == "done", runs[0]
    for k in ("brand_awareness", "lead_generation", "app_acquisition", "ecommerce"):
        call("POST", f"/v2/demo/{k}")
target = out / "template.db"
target.unlink(missing_ok=True)
con = sqlite3.connect(work / "seed.db")
con.execute("VACUUM INTO ?", (str(target),))      # one compact file without a write-ahead log
con.close()
shutil.rmtree(work)
print(target, target.stat().st_size // 1024, "KB")
