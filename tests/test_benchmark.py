"""Unit tests for random task generation and benchmarking."""

import pytest

from analyzer import generate_random_tasks, run_benchmark
from scheduler import TaskValidationError


def test_random_generator_reproducibility_and_modes():
    """Same seed produces identical task sets; deadline modes follow constraints."""
    res1 = generate_random_tasks(
        num_tasks=4,
        min_exec=1,
        max_exec=4,
        min_period=4,
        max_period=16,
        target_utilization=0.9,
        deadline_mode="constrained",
        seed=42,
    )
    res2 = generate_random_tasks(
        num_tasks=4,
        min_exec=1,
        max_exec=4,
        min_period=4,
        max_period=16,
        target_utilization=0.9,
        deadline_mode="constrained",
        seed=42,
    )
    assert res1["tasks"] == res2["tasks"]
    assert len(res1["tasks"]) == 4
    for t in res1["tasks"]:
        assert 1 <= t["execution_time"] <= 4
        assert 4 <= t["period"] <= 16
        assert t["deadline"] <= t["period"]

    imp = generate_random_tasks(
        num_tasks=3,
        min_exec=1,
        max_exec=3,
        min_period=4,
        max_period=12,
        target_utilization=0.8,
        deadline_mode="implicit",
        seed=99,
    )
    for t in imp["tasks"]:
        assert t["deadline"] == t["period"]


def test_random_generator_rejects_infeasible_utilization():
    """Infeasible target utilization raises an understandable TaskValidationError."""
    with pytest.raises(TaskValidationError):
        generate_random_tasks(
            num_tasks=4,
            min_exec=3,
            max_exec=4,
            min_period=4,
            max_period=5,
            target_utilization=0.2,  # min possible is 4 * 3/5 = 2.4
            deadline_mode="implicit",
        )


def test_benchmark_aggregates_and_sweep():
    """Benchmark aggregates metrics, wins, ties, and utilization sweep accurately."""
    res = run_benchmark(
        num_sets=8,
        num_tasks=3,
        min_exec=1,
        max_exec=3,
        min_period=4,
        max_period=12,
        target_utilization=0.7,
        target_utilization_max=1.3,
        deadline_mode="constrained",
        seed=123,
    )
    assert res["total_sets"] == 8
    assert res["wins"]["RM"] + res["wins"]["EDF"] + res["wins"]["MTS"] + res["ties"] == 8
    assert (
        res["mts_solver_breakdown"]["exact_count"]
        + res["mts_solver_breakdown"]["heuristic_count"]
        == 8
    )
    assert len(res["utilization_series"]) >= 2
    for algo in ("RM", "EDF", "MTS"):
        avg = res["averages"][algo]
        assert avg["avg_completed_jobs"] >= 0
        assert avg["avg_throughput"] >= 0
