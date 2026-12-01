"""Check the real API, scrape, log pipeline and trace parentage in a running stack."""
import base64
import json
import os
import re
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

def get(url, headers=None, status=200):
    try:
        with urlopen(Request(url, headers=headers or {}), timeout=8) as response:
            assert response.status == status, (url, response.status, status)
            return response.read()
    except HTTPError as exc:
        if exc.code != status:
            raise
        return exc.read()


def eventually(check):
    deadline = time.monotonic() + 90
    while True:
        try:
            if check():
                return
        except (URLError, TimeoutError):
            if time.monotonic() >= deadline:
                raise
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timed out: {check.__name__}")
        time.sleep(2)


slow_trace_id = uuid.uuid4().hex
trace_id = uuid.uuid4().hex
base = os.getenv("BASE_URL", f"http://127.0.0.1:{os.getenv('GATEWAY_PORT', '8080')}").rstrip("/")
path = base + "/api/v1/groups/2/items"
started = time.monotonic()
get(path, {
    "X-Demo-Delay-Ms": "600",
    "traceparent": f"00-{slow_trace_id}-0123456789abcdef-01",
})
assert time.monotonic() - started >= .55, "Demo delay was not applied"
payload = get(path, {
    "X-Demo-Fail": "1",
    "traceparent": f"00-{trace_id}-0123456789abcdef-01",
}, status=502)
assert json.loads(payload)["error"]["code"] == "bad_gateway"

prometheus = base + "/prometheus"
jaeger = base + "/jaeger"
grafana = base + "/grafana"
password = os.getenv("GRAFANA_ADMIN_PASSWORD", "admin")
auth = {"Authorization": "Basic " + base64.b64encode(f"admin:{password}".encode()).decode()}


def metrics_ready():
    query = 'sum by (job) (msa_http_requests_total{status=~"502|503"} > 0)'
    response = json.loads(get(prometheus + "/api/v1/query?" + urlencode({"query": query})))
    return {entry["metric"]["job"] for entry in response["data"]["result"]} == {"service1", "service2"}


def logs_ready():
    query = '{service=~"service[12]-.+"} |= "' + trace_id + '"'
    url = grafana + "/api/datasources/proxy/uid/loki/loki/api/v1/query_range?"
    response = json.loads(get(url + urlencode({"query": query}), auth))
    names = {stream["stream"]["service"] for stream in response["data"]["result"]}
    return "service1-v1" in names and bool(names & {"service2-v1-a", "service2-v1-b"})


def traces_ready():
    response = json.loads(get(jaeger + "/api/traces/" + trace_id))
    for trace in response.get("data") or []:
        spans = trace["spans"]
        by_id = {span["spanID"]: span["operationName"] for span in spans}
        for span in spans:
            if span["operationName"] != "/api/v1/items":
                continue
            for reference in span["references"]:
                if by_id.get(reference["spanID"]) == "GET /api/v1/items":
                    return any(s["operationName"] == "/api/v1/groups/{id}/items" for s in spans)
    return False


for check in (metrics_ready, logs_ready, traces_ready):
    eventually(check)
    print(check.__name__ + ": OK")

for uid in ("msa-metrics", "msa-logs"):
    assert json.loads(get(grafana + "/api/dashboards/uid/" + uid, auth))["dashboard"]["uid"] == uid
print("Grafana dashboards: OK")

proxy = grafana + "/api/datasources/proxy/uid/"
query = urlencode({"query": "up"})
assert json.loads(get(proxy + "prometheus/api/v1/query?" + query, auth))["data"]["result"]
assert json.loads(get(proxy + "jaeger/api/traces/" + trace_id, auth))["data"]
print("Grafana data sources through their subpaths: OK")


def browser_pages_ready():
    for url in (grafana + "/login", prometheus + "/targets", jaeger + "/"):
        page = get(url).decode()
        match = re.search(r'<script\b[^>]*\bsrc="([^"]+\.js(?:\?[^"]*)?)"', page, re.I)
        assert match, f"No frontend script in {url}"
        script = urljoin(url, match[1])
        assert script.startswith(url.rsplit("/", 1)[0] + "/"), script
        assert b"<html" not in get(script)[:100].lower(), script
    return True


eventually(browser_pages_ready)
print("Grafana, Prometheus and Jaeger pages and scripts through Caddy: OK")

rules = json.loads(get(prometheus + "/api/v1/rules"))["data"]["groups"]
rule_names = {rule["name"] for group in rules for rule in group["rules"]}
assert rule_names == {
    "msa:http_requests:rate1m", "msa:http_requests:increase1m",
    "msa:http_errors:ratio1m", "msa:http_duration_seconds:p95_1m",
    "MSAScrapeTargetDown", "MSAHighErrorRate", "MSAHighLatency",
}


def recording_rule_ready():
    query = urlencode({"query": "msa:http_requests:rate1m"})
    response = json.loads(get(prometheus + "/api/v1/query?" + query))
    return {entry["metric"]["job"] for entry in response["data"]["result"]} == {"service1", "service2"}


def saved_trace_searches_ready():
    end = int(time.time() * 1_000_000)
    query = {
        "service": "service1",
        "operation": "/api/v1/groups/{id}/items",
        "start": end - 3_600_000_000,
        "end": end,
        "limit": 20,
    }
    for filters, expected in (
        ({"minDuration": "500ms"}, slow_trace_id),
        ({"tags": json.dumps({"error": "true"})}, trace_id),
    ):
        response = json.loads(get(jaeger + "/api/traces?" + urlencode(query | filters)))
        if expected not in {trace["traceID"] for trace in response.get("data") or []}:
            return False
    return True


eventually(recording_rule_ready)
eventually(saved_trace_searches_ready)
page = get(jaeger + "/").decode()
assert "minDuration=500ms" in page and "/grafana/d/msa-metrics" in page
print("Prometheus recordings and alerts, Jaeger menu and trace searches: OK")
