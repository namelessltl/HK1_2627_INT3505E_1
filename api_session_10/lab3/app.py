"""Local Lab 3 API exposing RED metrics to Prometheus."""

import time

from flask import Flask, jsonify
from prometheus_client import CollectorRegistry
from prometheus_flask_exporter import PrometheusMetrics


def create_app():
    app = Flask(__name__)
    PrometheusMetrics(
        app,
        registry=CollectorRegistry(),
        group_by="endpoint",
        excluded_paths=[r"^/health$"],
        buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 1.5, 2.5, 5),
    )

    @app.post("/orders")
    def create_order():
        return jsonify(id=42), 201

    @app.get("/health")
    def health():
        return "ok", 200

    # These two local demonstration endpoints produce observable errors/latency.
    @app.get("/demo/error")
    def demo_error():
        return jsonify(err="simulated failure"), 503

    @app.get("/demo/slow")
    def demo_slow():
        time.sleep(1.2)
        return jsonify(status="ok"), 200

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8001, debug=False)
