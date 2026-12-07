"""Integration tests for Flask API endpoints and dashboard template."""

import time

from app import app


def test_index_serves_dashboard():
    client = app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "RTOS Scheduling Simulator" in html
    assert "lane-rm" in html
    assert "lane-edf" in html
    assert "lane-mts" in html


def test_api_simulate_valid_and_invalid():
    client = app.test_client()

    resp = client.post(
        "/api/simulate",
        json={
            "tasks": [
                {"id": 1, "execution_time": 3, "period": 6, "deadline": 3},
                {"id": 2, "execution_time": 2, "period": 6, "deadline": 4},
                {"id": 3, "execution_time": 2, "period": 6, "deadline": 5},
            ],
            "time_precision": "auto",
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["hyperperiod"] == 6
    assert data["algorithms"]["MTS"]["statistics"]["completed_jobs"] == 2
    assert data["algorithms"]["RM"]["statistics"]["completed_jobs"] == 1
    assert data["algorithms"]["EDF"]["statistics"]["completed_jobs"] == 1

    bad = client.post("/api/simulate", json={"tasks": [{"id": 1, "execution_time": -1, "period": 5}]})
    assert bad.status_code == 400
    assert "error" in bad.get_json()


def test_api_random_tasks_and_benchmark_flow():
    client = app.test_client()

    r_resp = client.post(
        "/api/random-tasks",
        json={
            "num_tasks": 3,
            "min_exec": 1,
            "max_exec": 3,
            "min_period": 4,
            "max_period": 12,
            "target_utilization": 0.85,
            "deadline_mode": "constrained",
            "seed": 77,
        },
    )
    assert r_resp.status_code == 200
    r_data = r_resp.get_json()
    assert len(r_data["tasks"]) == 3
    assert r_data["seed"] == 77

    b_resp = client.post(
        "/api/benchmark/start",
        json={
            "num_sets": 5,
            "num_tasks": 3,
            "min_exec": 1,
            "max_exec": 3,
            "min_period": 4,
            "max_period": 12,
            "target_utilization": 0.8,
            "target_utilization_max": 1.2,
            "deadline_mode": "constrained",
            "seed": 101,
        },
    )
    assert b_resp.status_code == 202
    job_id = b_resp.get_json()["job_id"]

    status_data = None
    for _ in range(40):
        s_resp = client.get(f"/api/benchmark/{job_id}/status")
        assert s_resp.status_code == 200
        status_data = s_resp.get_json()
        if status_data["status"] in ("completed", "failed"):
            break
        time.sleep(0.05)

    assert status_data is not None
    assert status_data["status"] == "completed"
    assert status_data["result"]["total_sets"] == 5
