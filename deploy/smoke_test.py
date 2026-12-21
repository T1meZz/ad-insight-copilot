"""Checks a running public demo. Standard library only.   python deploy/smoke_test.py https://your-demo.example"""
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")


class Visitor:
    def __init__(self) -> None:
        self.o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, path: str, method: str = "GET", body: object = None) -> tuple[int, str, dict]:
        r = urllib.request.Request(BASE + path, method=method, data=None if body is None else json.dumps(body).encode(), headers={"content-type": "application/json"})
        try:
            with self.o.open(r, timeout=120) as x:
                return x.status, x.read().decode(), dict(x.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(), dict(e.headers)


def check(name: str, ok: bool, detail: object = "") -> None:
    print("ok  " if ok else "FAIL", name, "" if ok else detail)
    if not ok:
        sys.exit(1)


for _ in range(90):       # a sleeping free host needs about a minute
    try:
        if Visitor().call("/api/health")[0] == 200:
            break
    except OSError:
        pass
    time.sleep(1)
a, b = Visitor(), Visitor()
check("data needs the page cookie", a.call("/api/v2/campaigns")[0] == 403)
s, page, head = a.call("/optimize/1")
check("deep links serve the app", s == 200 and '<div id="root">' in page)
check("security headers", "content-security-policy" in {k.lower() for k in head})
b.call("/")
check("demo mode is on", json.loads(a.call("/api/demo/status")[1])["public_demo"] is True)
check("no language model", json.loads(a.call("/api/settings/llm")[1])["is_mock"] is True)
rows = json.loads(a.call("/api/v2/campaigns")[1])
check("four demo campaigns", len(rows) == 4, rows)
s, text, _ = a.call("/api/v2/campaigns", "POST", {"name": "Private test", "profile_key": "ecommerce"})
check("a visitor can create a campaign", s == 201, text[:300])
check("other visitors do not see it", "Private test" in a.call("/api/v2/campaigns")[1] and "Private test" not in b.call("/api/v2/campaigns")[1])
check("uploads are refused", a.call("/api/v2/mapping/preview", "POST", {})[0] == 403)
check("API documentation is off", '"openapi"' not in a.call("/openapi.json")[1])
check("reset restores the start state", a.call("/api/demo/reset", "POST")[0] == 200 and "Private test" not in a.call("/api/v2/campaigns")[1])
check("Chinese report", "模拟数据" in a.call(f"/api/v2/campaigns/{rows[0]['id']}/report?lang=zh")[1])
print("All checks passed")
