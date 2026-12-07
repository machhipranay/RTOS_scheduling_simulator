"""Unit tests for Earliest Deadline First (EDF) scheduling."""

from scheduler import (
    JOB_STATUS_COMPLETED,
    JOB_STATUS_MISSED,
    generate_jobs,
    normalize_tasks,
    schedule_edf,
    schedule_rm,
)


def test_edf_succeeds_where_rm_misses():
    """EDF schedules feasible task sets with utilization up to 1.0 even when RM misses."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 2, "period": 5, "deadline": 5},
            {"id": 2, "execution_time": 4, "period": 7, "deadline": 7},
        ]
    )
    # Utilization = 2/5 + 4/7 = 0.4 + 0.5714 = 0.9714 <= 1.0
    # RM fails (T2_1 needs 4 in [0,7], interrupted at 5 by T1_2, completes at 8 > 7).
    jobs = generate_jobs(tasks, h)
    rm_res = schedule_rm(jobs, h)
    edf_res = schedule_edf(jobs, h)

    assert any(j.status == JOB_STATUS_MISSED for j in rm_res.jobs)
    assert all(j.status == JOB_STATUS_COMPLETED for j in edf_res.jobs)


def test_edf_preemption_by_earlier_absolute_deadline():
    """A newly arrived job with strictly earlier absolute deadline must preempt."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 3, "period": 6, "deadline": 6},
            {"id": 2, "execution_time": 1, "period": 4, "deadline": 2},
        ]
    )
    # H = 12.
    # At t=0: T1_1 (d=6), T2_1 (d=2). T2_1 runs [0,1].
    # At t=1: T1_1 runs [1,4] (rem=0? Wait: C=3, so [1,4] finishes!).
    # Let's make T1 C=4, P=6, D=6 and T2 C=1, P=3, D=2:
    tasks2, _, h2 = normalize_tasks(
        [
            {"id": 1, "execution_time": 4, "period": 6, "deadline": 6},
            {"id": 2, "execution_time": 1, "period": 3, "deadline": 2},
        ]
    )
    # H = 6:
    # [0,1] T2_1 (d=2)
    # [1,3] T1_1 (d=6, rem=2)
    # At t=3: T2_2 arrives (d=3+2=5 < 6) -> PREEMPTS T1_1!
    # [3,4] T2_2
    # [4,6] T1_1 finishes at 6 == d=6!
    jobs2 = generate_jobs(tasks2, h2)
    res = schedule_edf(jobs2, h2)
    assert res.preemptions == 1
    assert [(s.job_id, s.start_tick, s.end_tick) for s in res.segments] == [
        ("T2_1", 0, 1),
        ("T1_1", 1, 3),
        ("T2_2", 3, 4),
        ("T1_1", 4, 6),
    ]
    assert all(j.status == JOB_STATUS_COMPLETED for j in res.jobs)


def test_edf_tie_breaking_continues_running_job_and_uses_task_id():
    """Equal absolute deadlines continue currently running job; else smaller task ID."""
    # At t=0: T1 (C=1, P=6, D=6) and T2 (C=2, P=4, D=6) -> both d=6 at t=0.
    # Wait: let's test BOTH rules explicitly:
    # Rule A (t=0, neither running -> smaller task ID):
    tasks_id, _, h_id = normalize_tasks(
        [
            {"id": 3, "execution_time": 1, "period": 4, "deadline": 4},
            {"id": 1, "execution_time": 1, "period": 4, "deadline": 4},
        ]
    )
    res_id = schedule_edf(generate_jobs(tasks_id, h_id), h_id)
    assert res_id.segments[0].job_id == "T1_1"
    assert res_id.segments[1].job_id == "T3_1"

    # Rule B (currently running job tied with newly arrived job with smaller task ID):
    # T2 (id=2): C=3, P=6, D=6 -> T2_1 arrives at 0, d=6.
    # T1 (id=1): C=1, P=3, D=3 -> T1_1 arrives at 0 (d=3), T1_2 arrives at 3 (d=6!).
    # Trace:
    # [0, 1]: T1_1 (d=3) runs and completes.
    # [1, 3]: T2_1 (d=6) runs (rem=1).
    # At t=3: T1_2 arrives with d=3+3=6!
    # T2_1 (id=2, d=6) is currently running and tied with T1_2 (id=1, d=6)!
    # EDF MUST continue T2_1 without preemption -> [1, 4] is one contiguous segment!
    tasks_cont, _, h_cont = normalize_tasks(
        [
            {"id": 1, "execution_time": 1, "period": 3, "deadline": 3},
            {"id": 2, "execution_time": 3, "period": 6, "deadline": 6},
        ]
    )
    res_cont = schedule_edf(generate_jobs(tasks_cont, h_cont), h_cont)
    assert res_cont.preemptions == 0
    assert [(s.job_id, s.start_tick, s.end_tick) for s in res_cont.segments] == [
        ("T1_1", 0, 1),
        ("T2_1", 1, 4),
        ("T1_2", 4, 5),
    ]


def test_edf_missed_job_unfinished_at_hyperperiod():
    """Overloaded EDF records missed job remaining execution time if unfinished at H."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 3, "period": 4, "deadline": 4},
            {"id": 2, "execution_time": 3, "period": 4, "deadline": 4},
        ]
    )
    # H = 4, total demand = 6 > 4.
    # [0, 3] T1_1 completes at 3.
    # [3, 4] T2_1 runs 1 unit, misses deadline at 4 with remaining = 2.
    res = schedule_edf(generate_jobs(tasks, h), h)
    by_id = {j.job_id: j for j in res.jobs}
    assert by_id["T1_1"].status == JOB_STATUS_COMPLETED
    assert by_id["T2_1"].status == JOB_STATUS_MISSED
    assert by_id["T2_1"].completion_tick is None
    assert by_id["T2_1"].remaining_ticks == 2
