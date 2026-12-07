"""Unit tests for Maximum Throughput Scheduling (MTS)."""

from scheduler import (
    JOB_STATUS_COMPLETED,
    JOB_STATUS_DROPPED,
    generate_jobs,
    normalize_tasks,
    schedule_edf,
    schedule_mts,
    schedule_rm,
)


def test_mts_beats_rm_and_edf_by_dropping_blocking_job():
    """MTS drops an infeasible/blocking job so strictly more jobs complete on time."""
    # T1: C=2, P=4, D=4
    # T2: C=3, P=4, D=4
    # H = 4 -> total work = 5 > 4 -> at most 1 job can finish. Wait: make H=8!
    # T1: C=2, P=4, D=4 -> jobs at 0 (d=4), 4 (d=8)
    # T2: C=3, P=8, D=4 -> job at 0 (d=4)
    # Wait: in [0,4), T1_1 (C=2, d=4) + T2_1 (C=3, d=4) = 5 > 4 -> max 1 in [0,4), plus T1_2 in [4,8).
    # Even better: domino overload where EDF misses BOTH!
    # T1: C=3, P=6, D=3 (d=3)
    # T2: C=2, P=6, D=4 (d=4)
    # T3: C=2, P=6, D=5 (d=5)
    # H = 6:
    # RM & EDF:
    # - T1_1 runs [0, 3] (1 completed!).
    # - T2_1 (d=4) runs [3, 5] -> misses at 4!
    # - T3_1 (d=5) runs [5, 6] -> misses at 5!
    # RM & EDF complete ONLY 1 job!
    # MTS drops T1_1 (C=3), and runs T2_1 [0, 2] + T3_1 [2, 4] -> completes 2 jobs!
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 3, "period": 6, "deadline": 3},
            {"id": 2, "execution_time": 2, "period": 6, "deadline": 4},
            {"id": 3, "execution_time": 2, "period": 6, "deadline": 5},
        ]
    )
    jobs = generate_jobs(tasks, h)

    rm_res = schedule_rm(jobs, h)
    edf_res = schedule_edf(jobs, h)
    mts_res = schedule_mts(jobs, h)

    rm_done = sum(1 for j in rm_res.jobs if j.status == JOB_STATUS_COMPLETED)
    edf_done = sum(1 for j in edf_res.jobs if j.status == JOB_STATUS_COMPLETED)
    mts_done = sum(1 for j in mts_res.jobs if j.status == JOB_STATUS_COMPLETED)

    assert rm_done == 1
    assert edf_done == 1
    assert mts_done == 2
    assert mts_res.optimization_mode == "exact"
    assert mts_res.is_optimal is True

    by_id = {j.job_id: j for j in mts_res.jobs}
    assert by_id["T1_1"].status == JOB_STATUS_DROPPED
    assert by_id["T1_1"].drop_reason
    assert by_id["T2_1"].status == JOB_STATUS_COMPLETED
    assert by_id["T3_1"].status == JOB_STATUS_COMPLETED
    # Dropped job T1_1 must never appear in execution segments!
    assert all(s.job_id != "T1_1" for s in mts_res.segments)


def test_mts_dropping_instance_does_not_affect_future_instances():
    """Dropping T1_1 must still allow T1_2 in the next period to execute and complete."""
    # T1: C=3, P=4, D=4 -> T1_1 at [0,4), T1_2 at [4,8)
    # T2: C=2, P=8, D=4 -> T2_1 at [0,4)
    # T3: C=2, P=8, D=4 -> T3_1 at [0,4)
    # In [0,4): T2_1 (2) + T3_1 (2) = 4 -> MTS drops T1_1 (3) and completes T2_1, T3_1!
    # In [4,8): T1_2 arrives alone and completes at 7!
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 3, "period": 4, "deadline": 4},
            {"id": 2, "execution_time": 2, "period": 8, "deadline": 4},
            {"id": 3, "execution_time": 2, "period": 8, "deadline": 4},
        ]
    )
    jobs = generate_jobs(tasks, h)
    mts_res = schedule_mts(jobs, h)

    by_id = {j.job_id: j for j in mts_res.jobs}
    assert by_id["T1_1"].status == JOB_STATUS_DROPPED
    assert by_id["T1_2"].status == JOB_STATUS_COMPLETED
    assert by_id["T2_1"].status == JOB_STATUS_COMPLETED
    assert by_id["T3_1"].status == JOB_STATUS_COMPLETED
    assert mts_res.is_optimal is True


def test_mts_tie_breaking_earlier_completion_then_edf_then_rm():
    """MTS tie-breaking: 1) earlier completions, 2) EDF, 3) RM."""
    # Tie-breaker 1: earlier completions
    # T1: C=3, P=4, D=3 (abs d=3)
    # T2: C=1, P=4, D=4 (abs d=4)
    # Both fit in H=4!
    # EDF runs T1_1 [0,3] then T2_1 [3,4] -> completions at (3, 4).
    # MTS can run T2_1 [0,1] then T1_1 [1,4]? Wait: T1_1 has d=3 so T1_1 can't run [1,4]!
    # Use D1=4, D2=5, P=6? Wait: if D1=4, D2=5, H=6:
    # EDF runs T1_1 [0,3] (d=4), T2_1 [3,4] (d=5) -> completions (3, 4).
    # MTS runs T2_1 [0,1] (keeps T1_1 feasible since 1+3=4<=4!), T1_1 [1,4] -> completions (1, 4)!
    tasks1, _, h1 = normalize_tasks(
        [
            {"id": 1, "execution_time": 3, "period": 6, "deadline": 4},
            {"id": 2, "execution_time": 1, "period": 6, "deadline": 5},
        ]
    )
    res1 = schedule_mts(generate_jobs(tasks1, h1), h1)
    assert [(s.job_id, s.start_tick, s.end_tick) for s in res1.segments] == [
        ("T2_1", 0, 1),
        ("T1_1", 1, 4),
    ]

    # Tie-breaker 2: same completion time -> prefer EDF (earlier deadline)
    # T1: C=2, P=4, D=3 (d=3)
    # T2: C=2, P=4, D=2 (d=2)
    # Max 1 job? Wait: 2+2=4 > 3, so max 1 job!
    # Both complete 1 job at t=2. T2_1 has earlier deadline (2 < 3), so EDF priority picks T2_1!
    tasks2, _, h2 = normalize_tasks(
        [
            {"id": 1, "execution_time": 2, "period": 4, "deadline": 3},
            {"id": 2, "execution_time": 2, "period": 4, "deadline": 2},
        ]
    )
    res2 = schedule_mts(generate_jobs(tasks2, h2), h2)
    by_id2 = {j.job_id: j for j in res2.jobs}
    assert by_id2["T2_1"].status == JOB_STATUS_COMPLETED
    assert by_id2["T1_1"].status == JOB_STATUS_DROPPED

    # Tie-breaker 3: same completion time and same deadline -> prefer RM (shorter period)
    tasks3, _, h3 = normalize_tasks(
        [
            {"id": 1, "execution_time": 2, "period": 8, "deadline": 3},
            {"id": 2, "execution_time": 2, "period": 4, "deadline": 3},
        ]
    )
    # At t=0: T1_1 (C=2, P=8, d=3), T2_1 (C=2, P=4, d=3). Max 1 in [0,3).
    # Both complete 1 job at t=2, both d=3. RM prefers T2_1 (P=4 < P=8)!
    res3 = schedule_mts(generate_jobs(tasks3, h3), h3)
    by_id3 = {j.job_id: j for j in res3.jobs}
    assert by_id3["T2_1"].status == JOB_STATUS_COMPLETED
    assert by_id3["T1_1"].status == JOB_STATUS_DROPPED


def test_mts_heuristic_mode_distinction():
    """When node budget is exhausted, MTS cleanly marks heuristic mode."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 2, "period": 3, "deadline": 3},
            {"id": 2, "execution_time": 2, "period": 4, "deadline": 4},
            {"id": 3, "execution_time": 2, "period": 5, "deadline": 5},
        ]
    )
    jobs = generate_jobs(tasks, h)
    # Force node budget exhaustion to verify heuristic labeling.
    res = schedule_mts(jobs, h, max_nodes=3, time_limit_sec=1.0)
    assert res.optimization_mode == "heuristic"
    assert res.is_optimal is False
    completed = sum(1 for j in res.jobs if j.status == JOB_STATUS_COMPLETED)
    assert completed > 0


def test_mts_deadline_beyond_hyperperiod_handling():
    """MTS accounts for jobs whose deadlines extend beyond H without running past H."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 2, "period": 3, "deadline": 3},
            {"id": 2, "execution_time": 3, "period": 6, "deadline": 10},
        ]
    )
    # H = 6. T1_1 at [0,3), T1_2 at [3,6), T2_1 at [0, 10).
    # Total work = 2 + 2 + 3 = 7 > 6 -> max 2 jobs can complete in [0, 6)!
    # Completing T1_1 and T1_2 finishes 2 jobs (T2_1 dropped).
    jobs = generate_jobs(tasks, h)
    res = schedule_mts(jobs, h)
    assert all(s.end_tick <= h for s in res.segments)
    completed = [j for j in res.jobs if j.status == JOB_STATUS_COMPLETED]
    assert len(completed) == 2
    assert res.is_optimal is True
