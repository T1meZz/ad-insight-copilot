"""Chinese reports: same rules as the interface, numbers unchanged."""
import json
import re
from pathlib import Path

from app.i18n import DICT, translate, translate_markdown

FE = Path(__file__).resolve().parents[2] / "frontend" / "src" / "i18n"


def test_same_dictionary_and_results_as_the_frontend():
    assert DICT == json.loads((FE / "zh.json").read_text(encoding="utf-8"))
    for en, zh in json.loads((FE / "cases.json").read_text(encoding="utf-8")).items():
        assert translate(en) == zh


def test_markdown_structure_survives():
    assert translate_markdown("## Summary\n| Round | KPI |\n|---|---|\n- **CTR** -18.9%, 92% of the KPI change.") == "## 摘要\n| 轮次 | KPI |\n|---|---|\n- **CTR** -18.9%，占 KPI 变化的 92%。"


def test_chinese_reports_keep_every_number(client):
    h = {"X-Workspace": "i18n"}
    cid = client.post("/api/v2/demo/ecommerce", headers=h).json()["id"]
    num = lambda s: sorted(re.findall(r"\d[\d,.]*\d|\d", re.sub(r"Generated.*|生成时间.*", "", s)))  # noqa: E731
    for kind in ("executive", "lifecycle", "strategies", "round"):
        en, zh = (client.get(f"/api/v2/campaigns/{cid}/report?kind={kind}&round_number=1&lang={x}", headers=h).json() for x in ("en", "zh"))
        assert num(en["markdown"]) == num(zh["markdown"]) and re.search("[\u4e00-\u9fff]", zh["title"])
        left = [x for x in zh["markdown"].split("\n") if re.search(r"[a-z]{3,} [a-z]{3,} [a-z]{3,}", x.replace("Home goods store", ""))]
        assert left == []
    assert '<html lang="zh-CN">' in client.get(f"/api/v2/campaigns/{cid}/report?format=html&lang=zh", headers=h).text
    assert client.get(f"/api/v2/campaigns/{cid}/report?lang=fr", headers=h).status_code == 422
