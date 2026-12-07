"""Unit tests for validation, hyperperiod, decimal time, and full simulation."""

import pytest

from analyzer import run_simulation
from scheduler import (
    TaskValidationError,
    generate_jobs,
    normalize_tasks,
    pick_next_job,
    ticks_to_time,
)


def test_hyperperiod_and_job_generation_integer():
    """Verify exact LCM hyperperiod, job releases, and absolute deadlines."""
    tasks, step, h_ticks = normalize_tasks(
        [
            {"id": 1, "execution_time": 2, "period": 6, "deadline": 5},
            {"id": 2, "execution_time": 3, "period": 8},  # D defaults to P=8
            {"id": 3, "execution_time": 3, "period": 12, "deadline": 10},
        ]
    )
    assert ticks_to_time(h_ticks, step) == 24
    assert tasks[1].deadline == 8

    jobs = generate_jobs(tasks, h_ticks)
    # T1: 24/6 = 4 jobs; T2: 24/8 = 3 jobs; T3: 24/12 = 2 jobs -> 9 jobs total
    assert len(jobs) == 9
    t1_jobs = [j for j in jobs if j.task_id == 1]
    assert [(j.job_id, j.arrival_tick, j.absolute_deadline_ticks) for j in t1_jobs] == [
        ("T1_1", 0, 5),
        ("T1_2", 6, 11),
        ("T1_3", 12, 17),
        ("T1_4", 18, 23),
    ]


def test_decimal_time_precision_and_simulation():
    """Decimal execution times, periods, and deadlines simulate accurately without float drift."""
    res = run_simulation(
        [
            {"id": 1, "execution_time": 0.5, "period": 1.5, "deadline": 1.5},
            {"id": 2, "execution_time": 1.0, "period": 2.0, "deadline": 2.0},
        ]
    )
    # LCM(1.5, 2.0) = 6.0
    assert res["hyperperiod"] == 6
    assert res["total_jobs_released"] == 7  # 4 from T1 + 3 from T2

    for algo in ("RM", "EDF", "MTS"):
        stats = res["algorithms"][algo]["statistics"]
        assert stats["completed_jobs"] == 7
        assert stats["missed_jobs"] == 0
        # 4 * 0.5 + 3 * 1.0 = 5.0 out of 6.0 -> 83.33%
        assert abs(stats["cpu_utilization"] - 83.33) < 0.05
        assert abs(stats["idle_time"] - 1.0) < 1e-6


def test_configurable_decimal_precision_normalization():
    """Explicit time_precision normalizes decimal inputs consistently."""
    tasks, step, h_ticks = normalize_tasks(
        [
            {"id": 1, "execution_time": 0.25, "period": 0.75},
            {"id": 2, "execution_time": 0.5, "period": 1.5},
        ],
        time_precision=0.25,
    )
    assert float(step) == 0.25
    assert ticks_to_time(h_ticks, step) == 1.5
    assert tasks[0].execution_ticks == 1
    assert tasks[0].period_ticks == 3


def test_simultaneous_arrivals_and_completions():
    """Job completing exactly at t when a new job arrives and its own deadline is t succeeds."""
    res = run_simulation(
        [
            {"id": 1, "execution_time": 2, "period": 4, "deadline": 2},
            {"id": 2, "execution_time": 2, "period": 4, "deadline": 4},
        ]
    )
    # At t=0: T1_1 (d=2), T2_1 (d=4). T1_1 runs [0, 2], finishes at t=2 == d=2!
    # T2_1 runs [2, 4], finishes at t=4 == d=4 when next period would start!
    for algo in ("RM", "EDF", "MTS"):
        stats = res["algorithms"][algo]["statistics"]
        assert stats["completed_jobs"] == 2
        assert stats["missed_jobs"] == 0
        assert stats["dropped_jobs_count"] == 0


def test_deadlines_greater_than_periods():
    """Arbitrary positive deadlines > period are accepted and scheduled properly."""
    res = run_simulation(
        [
            {"id": 1, "execution_time": 2, "period": 4, "deadline": 6},
            {"id": 2, "execution_time": 2, "period": 8, "deadline": 12},
        ]
    )
    assert res["hyperperiod"] == 8
    for algo in ("RM", "EDF", "MTS"):
        assert res["algorithms"][algo]["statistics"]["completed_jobs"] == 3
        assert res["algorithms"][algo]["statistics"]["missed_jobs"] == 0


def test_input_validation_rejects_invalid_inputs():
    """Negative, zero, empty, duplicate ID, and non-numeric inputs raise TaskValidationError."""
    with pytest.raises(TaskValidationError):
        normalize_tasks([])

    with pytest.raises(TaskValidationError):
        normalize_tasks([{"id": 1, "execution_time": 0, "period": 5}])

    with pytest.raises(TaskValidationError):
        normalize_tasks([{"id": 1, "execution_time": 2, "period": -3}])

    with pytest.raises(TaskValidationError):
        normalize_tasks([{"id": 1, "execution_time": 2, "period": 5, "deadline": 0}])

    with pytest.raises(TaskValidationError):
        normalize_tasks([{"id": 1, "execution_time": "abc", "period": 5}])

    with pytest.raises(TaskValidationError):
        normalize_tasks(
            [
                {"id": 1, "execution_time": 1, "period": 4},
                {"id": 1, "execution_time": 2, "period": 6},
            ]
        )


def test_mts_dropped_jobs_not_counted_as_missed_or_completed():
    """Verify MTS dropped jobs are tracked separately from missed and completed jobs."""
    res = run_simulation(
        [
            {"id": 1, "execution_time": 3, "period": 6, "deadline": 3},
            {"id": 2, "execution_time": 2, "period": 6, "deadline": 4},
            {"id": 3, "execution_time": 2, "period": 6, "deadline": 5},
        ]
    )
    mts = res["algorithms"]["MTS"]
    stats = mts["statistics"]
    assert stats["total_jobs"] == 3
    assert stats["completed_jobs"] == 2
    assert stats["missed_jobs"] == 0
    assert stats["dropped_jobs"] == 1
    assert len(mts["dropped_jobs"]) == 1
    assert mts["dropped_jobs"][0]["job_id"] == "T1_1"
    assert mts["dropped_jobs"][0]["reason"]
    assert res["comparison"]["completed_jobs_winners"] == ["MTS"]


def test_pick_next_job_by_policy():
    """Verify pick_next_job extracts the expected job for RM, EDF, and MTS."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 3, "period": 4, "deadline": 10},
            {"id": 2, "execution_time": 1, "period": 8, "deadline": 5},
        ]
    )
    jobs = generate_jobs(tasks, h)
    ready = [j for j in jobs if j.arrival_tick == 0]

    assert pick_next_job(ready, "RM").job_id == "T1_1"
    assert pick_next_job(ready, "EDF").job_id == "T2_1"
    assert pick_next_job(ready, "MTS").job_id == "T2_1"
    assert pick_next_job([], "RM") is None
