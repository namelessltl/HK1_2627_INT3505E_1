"""Verify Assignment 3 against the running Prometheus and Grafana services."""

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


DASHBOARD_UID = "assignment-red"
DATASOURCE_UID = "lab3-prometheus"
QUERIES = {
    "request_rate_rps": 'sum(rate(flask_http_request_total{job="flask-api"}[5m]))',
    "server_error_percent": (
        '100 * (sum(rate(flask_http_request_total{job="flask-api",status=~"5.."}[5m])) '
        'or vector(0)) / clamp_min(sum(rate(flask_http_request_total{job="flask-api"}[5m])), 1e-9)'
    ),
    "p95_latency_ms": (
        '1000 * histogram_quantile(0.95, sum by (le) '
        '(rate(flask_http_request_duration_seconds_bucket{job="flask-api"}[5m])))'
    ),
    "p99_latency_ms": (
        '1000 * histogram_quantile(0.99, sum by (le) '
        '(rate(flask_http_request_duration_seconds_bucket{job="flask-api"}[5m])))'
    ),
}
TRAFFIC_HELP = (
    "No recent request observations. From the repository root, run "
    "python api_session_10/lab3/traffic.py --duration 60 --rps 5, "
    "wait for at least two scrapes (about 20 seconds), then retry."
)


class VerificationError(Exception):
    """A running service did not meet an assignment requirement."""


def require(condition, message):
    if not condition:
        raise VerificationError(message)


def base_url(value):
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and parsed.port != 0
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
            and not any(character.isspace() for character in value)
        )
    except ValueError:
        valid = False
    if not valid:
        raise argparse.ArgumentTypeError("use an HTTP(S) base URL without credentials, query or fragment")
    return value.rstrip("/")


def fetch_json(base, path):
    request = Request(base + path, headers={"Accept": "application/json"})
    try:
        with urlopen(request, timeout=8) as response:
            data = json.load(response)
    except HTTPError as error:
        status = error.code
        error.close()
        raise VerificationError(f"GET {base + path}: HTTP {status}") from error
    except (URLError, OSError, ValueError) as error:
        raise VerificationError(f"GET {base + path} failed: {error}") from error
    require(isinstance(data, dict), f"GET {base + path}: expected a JSON object")
    return data


def prometheus_data(base, path):
    response = fetch_json(base, path)
    require(response.get("status") == "success", f"Prometheus API failed: {response.get('error', 'unknown error')}")
    data = response.get("data")
    require(isinstance(data, dict), "Prometheus API did not return an object in data")
    return data


def query_number(base, expression, evaluation_time):
    data = prometheus_data(base, "/api/v1/query?" + urlencode({"query": expression, "time": evaluation_time}))
    require(data.get("resultType") == "vector", "Prometheus query did not return an instant vector")
    result = data.get("result", [])
    require(isinstance(result, list) and len(result) == 1, TRAFFIC_HELP)
    try:
        value = float(result[0]["value"][1])
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise VerificationError("Prometheus returned an invalid numeric sample") from error
    require(math.isfinite(value), TRAFFIC_HELP)
    return value


def verify(args):
    targets = prometheus_data(args.prometheus_url, "/api/v1/targets?state=active").get("activeTargets", [])
    checked_targets = []
    for job in ("flask-api", "redis"):
        matching = [target for target in targets if target.get("labels", {}).get("job") == job]
        require(matching, f"Prometheus target for job {job!r} is missing")
        for target in matching:
            require(target.get("health") == "up", f"Target {job!r} is not UP: {target.get('lastError', '')}")
            checked_targets.append({"job": job, "instance": target.get("labels", {}).get("instance"), "health": "up"})

    grafana_health = fetch_json(args.grafana_url, "/api/health")
    require(grafana_health.get("database") == "ok", "Grafana database health is not ok")
    datasource = fetch_json(args.grafana_url, f"/api/datasources/uid/{DATASOURCE_UID}/health")
    require(str(datasource.get("status", "")).upper() == "OK", f"Grafana datasource is unhealthy: {datasource.get('message', '')}")

    dashboard_response = fetch_json(args.grafana_url, f"/api/dashboards/uid/{DASHBOARD_UID}")
    dashboard = dashboard_response.get("dashboard", {})
    require(dashboard.get("uid") == DASHBOARD_UID, "Assignment dashboard UID is incorrect")
    panels = dashboard.get("panels", [])
    require(len(panels) == 4, f"Assignment dashboard must contain exactly four panels, found {len(panels)}")
    expected_units = ["reqps", "percent", "ms", "ms"]
    for panel, expression, unit in zip(panels, QUERIES.values(), expected_units):
        require(panel.get("type") == "timeseries", "All four RED panels must be time series")
        require(panel.get("datasource", {}).get("uid") == DATASOURCE_UID, "Panel datasource UID is incorrect")
        require(panel.get("fieldConfig", {}).get("defaults", {}).get("unit") == unit, "Panel display unit is incorrect")
        require(any(target.get("expr") == expression for target in panel.get("targets", [])), f"Panel {panel.get('title')!r} does not use its expected RED query")

    evaluated_at = datetime.now(timezone.utc)
    metrics = {
        name: query_number(args.prometheus_url, expression, evaluated_at.timestamp())
        for name, expression in QUERIES.items()
    }
    require(metrics["request_rate_rps"] >= 0, "Request rate cannot be negative")
    require(0 <= metrics["server_error_percent"] <= 100, "5xx percentage must be between zero and 100")
    require(metrics["p95_latency_ms"] >= 0 and metrics["p99_latency_ms"] >= metrics["p95_latency_ms"], "Latency quantiles are inconsistent")
    if args.require_traffic:
        require(metrics["request_rate_rps"] > 0, TRAFFIC_HELP)
        require(metrics["p95_latency_ms"] > 0 and metrics["p99_latency_ms"] > 0, TRAFFIC_HELP)

    groups = prometheus_data(args.prometheus_url, "/api/v1/rules?type=alert").get("groups", [])
    rules = [rule for group in groups for rule in group.get("rules", []) if rule.get("name") == "ApiP95High"]
    require(len(rules) == 1, f"Expected one ApiP95High alert rule, found {len(rules)}")
    rule = rules[0]
    require(rule.get("health") == "ok", f"ApiP95High health is not ok: {rule.get('lastError', '')}")
    require(rule.get("duration") == 300, "ApiP95High must hold its condition for 300 seconds")
    expected_alert_expression = (
        'histogram_quantile(0.95,sumby(le)(rate('
        'flask_http_request_duration_seconds_bucket{job="flask-api"}[5m])))>1'
    )
    require("".join(rule.get("query", "").split()) == expected_alert_expression, "ApiP95High expression differs from the required p95 > 1 second rule")
    require(rule.get("labels", {}).get("severity") == "warning", "ApiP95High severity must be warning")

    return {
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "prometheus_url": args.prometheus_url,
        "grafana_url": args.grafana_url,
        "metrics_evaluated_at": evaluated_at.isoformat(),
        "targets": checked_targets,
        "grafana_version": grafana_health.get("version"),
        "datasource": {"uid": DATASOURCE_UID, "health": datasource["status"]},
        "dashboard": {"uid": DASHBOARD_UID, "title": dashboard.get("title"), "panel_count": len(panels)},
        "metrics": metrics,
        "alert": {"name": rule["name"], "health": rule["health"], "hold_seconds": rule["duration"], "state": rule.get("state")},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prometheus-url", type=base_url, default="http://127.0.0.1:9090")
    parser.add_argument("--grafana-url", type=base_url, default="http://127.0.0.1:3000")
    parser.add_argument("--require-traffic", action="store_true", help="also require positive request rate and latency samples")
    parser.add_argument("--output", type=Path, help="write the successful verification report as JSON")
    args = parser.parse_args()
    try:
        report = verify(args)
        rendered = json.dumps(report, indent=2, ensure_ascii=False)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered + "\n", encoding="utf-8")
    except (VerificationError, OSError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(rendered)
    print("PASS: real Prometheus scrapes, four Grafana RED panels and ApiP95High are verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
