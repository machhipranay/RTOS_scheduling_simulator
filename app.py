"""Flask web application for the RTOS Scheduling Simulator and Comparative Analyzer."""

from __future__ import annotations

from flask import Flask, jsonify, render_template, request

from analyzer import (
    BenchmarkManager,
    generate_random_tasks,
    run_simulation,
)
from scheduler import TaskValidationError


app = Flask(__name__)
benchmark_manager = BenchmarkManager()


@app.get("/")
def index():
    """Serve the interactive RTOS scheduling dashboard."""
    return render_template("index.html")


@app.post("/api/simulate")
def api_simulate():
    """Validate task set and simulate RM, EDF, and MTS over one hyperperiod."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON request body."}), 400

    tasks = payload.get("tasks")
    if not isinstance(tasks, list):
        return jsonify({"error": "Field 'tasks' must be a list of task objects."}), 400

    time_precision = payload.get("time_precision", "auto")

    try:
        result = run_simulation(tasks, time_precision=time_precision)
        return jsonify(result), 200
    except TaskValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"Simulation error: {exc}"}), 500


@app.post("/api/random-tasks")
def api_random_tasks():
    """Generate a reproducible random periodic task set."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON request body."}), 400

    try:
        result = generate_random_tasks(
            num_tasks=payload.get("num_tasks", 4),
            min_exec=payload.get("min_exec", 1),
            max_exec=payload.get("max_exec", 4),
            min_period=payload.get("min_period", 4),
            max_period=payload.get("max_period", 16),
            target_utilization=payload.get("target_utilization", 1.0),
            deadline_mode=payload.get("deadline_mode", "implicit"),
            seed=payload.get("seed"),
            time_precision=payload.get("time_precision"),
        )
        return jsonify(result), 200
    except TaskValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"Random generation error: {exc}"}), 500


@app.post("/api/benchmark/start")
def api_benchmark_start():
    """Start an asynchronous randomized benchmark across many task sets."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON request body."}), 400

    try:
        job_id = benchmark_manager.start(payload)
        return jsonify({"job_id": job_id}), 202
    except TaskValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"Failed to start benchmark: {exc}"}), 500


@app.get("/api/benchmark/<job_id>/status")
def api_benchmark_status(job_id: str):
    """Poll progress and results of an asynchronous benchmark."""
    status = benchmark_manager.get_status(job_id)
    if status is None:
        return jsonify({"error": "Benchmark job not found."}), 404
    return jsonify(status), 200


@app.post("/api/benchmark/<job_id>/cancel")
def api_benchmark_cancel(job_id: str):
    """Request cancellation of a running benchmark."""
    ok = benchmark_manager.cancel(job_id)
    if not ok:
        return jsonify({"error": "Benchmark job not found."}), 404
    return jsonify({"cancelled": True}), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
