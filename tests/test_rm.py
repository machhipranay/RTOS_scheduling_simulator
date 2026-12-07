"""Unit tests for Rate Monotonic (RM) scheduling."""

from scheduler import (
    JOB_STATUS_COMPLETED,
    JOB_STATUS_MISSED,
    JOB_STATUS_PENDING,
    generate_jobs,
    normalize_tasks,
    schedule_rm,
)


def test_rm_priority_uses_period_not_deadline():
    """RM must prioritize shorter period even if another task has shorter relative deadline."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 2, "period": 4, "deadline": 10},  # shorter period
            {"id": 2, "execution_time": 2, "period": 8, "deadline": 2},   # shorter deadline
        ]
    )
    jobs = generate_jobs(tasks, h)
    res = schedule_rm(jobs, h)

    assert res.segments[0].job_id == "T1_1"
    assert (res.segments[0].start_tick, res.segments[0].end_tick) == (0, 2)
    assert res.segments[1].job_id == "T2_1"
    assert (res.segments[1].start_tick, res.segments[1].end_tick) == (2, 4)

    t2_1 = next(j for j in res.jobs if j.job_id == "T2_1")
    assert t2_1.status == JOB_STATUS_MISSED
    assert t2_1.missed_at_tick == 2
    assert t2_1.completion_tick == 4


def test_rm_preemption_and_idle():
    """Higher-priority job arriving mid-execution must preempt running lower-priority job."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 1, "period": 4, "deadline": 4},
            {"id": 2, "execution_time": 2, "period": 6, "deadline": 6},
        ]
    )
    # H = 12
    # t=0: T1_1 [0,1], T2_1 [1,3], idle [3,4], T1_2 [4,5], idle [5,6],
    # T2_2 [6,8], T1_3 [8,9] (T1_3 preempts T2_2 at t=8? No, T2_2 finished at 8!)
    jobs = generate_jobs(tasks, h)
    res = schedule_rm(jobs, h)
    assert res.idle_ticks > 0
    assert all(j.status == JOB_STATUS_COMPLETED for j in res.jobs)

    # Explicit preemption case:
    tasks2, _, h2 = normalize_tasks(
        [
            {"id": 1, "execution_time": 1, "period": 3, "deadline": 3},
            {"id": 2, "execution_time": 3, "period": 6, "deadline": 6},
        ]
    )
    # H = 6:
    # [0,1] T1_1
    # [1,3] T2_1 (remaining 1)
    # [3,4] T1_2 preempts T2_1!
    # [4,5] T2_1 resumes and finishes
    # [5,6] idle
    jobs2 = generate_jobs(tasks2, h2)
    res2 = schedule_rm(jobs2, h2)
    assert res2.preemptions == 1
    assert [(s.job_id, s.start_tick, s.end_tick) for s in res2.segments] == [
        ("T1_1", 0, 1),
        ("T2_1", 1, 3),
        ("T1_2", 3, 4),
        ("T2_1", 4, 5),
    ]
    assert res2.idle_ticks == 1


def test_rm_equal_period_tie_breaking():
    """Equal-period tie-breaking prefers currently running job, else smaller task ID."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 2, "execution_time": 2, "period": 6, "deadline": 6},
            {"id": 1, "execution_time": 2, "period": 6, "deadline": 6},
        ]
    )
    jobs = generate_jobs(tasks, h)
    res = schedule_rm(jobs, h)
    # At t=0 neither is running, smaller task ID (T1) goes first.
    assert res.segments[0].job_id == "T1_1"
    assert res.segments[1].job_id == "T2_1"
    assert res.preemptions == 0

    # Now test "continue currently running job if tied":
    # T2 (P=6) starts at t=0 (Wait: T1 (P=3) finishes at 1, then T2 (P=6) starts at 1..4).
    # At t=3 T3 (P=6, id=1) arrives! T2 (id=2, P=6) is currently running and tied with T3 (id=1, P=6).
    # T2 MUST continue without preemption!
    tasks_cont, _, h_cont = normalize_tasks(
        [
            {"id": 2, "execution_time": 3, "period": 6, "deadline": 6},
            {"id": 1, "execution_time": 1, "period": 6, "deadline": 6},
        ]
    )
    # Modify arrival indirectly? All periodic tasks release at t=0.
    # To test a tied job arriving while another tied job is running, make T2 have P=4 and T1 have P=4?
    # Wait: if both have equal periods, they release at the same multiples of P!
    # Wait: what if T1 has period 6 (arrives 0, 6) and T2 has period 6 (arrives 0, 6) — they always release together.
    # Can a tied job arrive mid-run of another equal-period job? Only if another task with same period wasn't released yet? No, periodic tasks start at t=0.
    # Actually, if two jobs of the SAME task exist (when D > P and previous job wasn't finished), T1_1 continues over T1_2!
    tasks_same, _, h_same = normalize_tasks(
        [
            {"id": 1, "execution_time": 3, "period": 4, "deadline": 8},
            {"id": 2, "execution_time": 1, "period": 8, "deadline": 8},
        ]
    )
    jobs_same = generate_jobs(tasks_same, h_same)
    res_same = schedule_rm(jobs_same, h_same)
    # T1_1 runs [0, 3], no preemption; T2_1 runs [3, 4], T1_2 runs [4, 7]
    assert res_same.preemptions == 0


def test_rm_deadline_beyond_hyperperiod_pending_and_exact_completion():
    """Job completing exactly at deadline succeeds; unfinished job with D > H is pending."""
    tasks, _, h = normalize_tasks(
        [
            {"id": 1, "execution_time": 3, "period": 4, "deadline": 3},
            {"id": 2, "execution_time": 3, "period": 6, "deadline": 10},
        ]
    )
    # H = 12.
    # T1 releases at 0, 4, 8 (needs 9 units total).
    # T2 releases at 0 (D=10 -> abs=10), 6 (D=10 -> abs=16 > H!).
    # Schedule:
    # [0, 3] T1_1 (finishes at 3 == deadline 3 -> completed_on_time!)
    # [3, 4] T2_1 (rem=2)
    # [4, 7] T1_2 (preempts T2_1, finishes at 7 == deadline 7)
    # [7, 8] T2_1 (rem=1)
    # [8, 11] T1_3 (preempts T2_1, finishes at 11 == deadline 11)
    # [11, 12] T2_1 finishes at 12 (missed deadline 10 at t=10!).
    # T2_2 released at 6 (abs deadline 16 > 12) never ran: remaining=3 at t=12 -> PENDING!
    jobs = generate_jobs(tasks, h)
    res = schedule_rm(jobs, h)

    by_id = {j.job_id: j for j in res.jobs}
    assert by_id["T1_1"].status == JOB_STATUS_COMPLETED
    assert by_id["T1_2"].status == JOB_STATUS_COMPLETED
    assert by_id["T1_3"].status == JOB_STATUS_COMPLETED
    assert by_id["T2_1"].status == JOB_STATUS_MISSED
    assert by_id["T2_1"].missed_at_tick == 10
    assert by_id["T2_1"].completion_tick == 12
    assert by_id["T2_2"].status == JOB_STATUS_PENDING
    assert by_id["T2_2"].remaining_ticks == 3
