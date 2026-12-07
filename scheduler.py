"""Core RTOS Scheduling Algorithms: RM, EDF, and MTS.

This module contains only the core scheduling logic:
- Task & Job models, precision normalization, and hyperperiod job generation
- `pick_next_job`: unified policy-based job extractor (RM, EDF, MTS)
- `schedule_rm`: Rate Monotonic (RM) fixed-priority scheduler
- `schedule_edf`: Earliest Deadline First (EDF) dynamic-priority scheduler
- `schedule_mts`: Maximum Throughput Scheduling (MTS) custom scheduler
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import heapq
import math
import time
from typing import Any, Iterable, Optional, Sequence

MAX_AUTO_DECIMAL_PLACES = 6
DEFAULT_MAX_JOBS = 20000

JOB_STATUS_COMPLETED = "completed_on_time"
JOB_STATUS_MISSED = "missed"
JOB_STATUS_DROPPED = "dropped"
JOB_STATUS_PENDING = "pending"


class TaskValidationError(ValueError):
    """Raised when task parameters or precision settings are invalid."""


def parse_positive_decimal(value: Any, field_name: str) -> Decimal:
    """Parse an input value into a strictly positive finite Decimal."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        raise TaskValidationError(f"{field_name} is required and must be positive.")
    if isinstance(value, bool):
        raise TaskValidationError(f"{field_name} must be a valid positive number.")

    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise TaskValidationError(f"{field_name} must be a valid number.") from exc

    if not dec.is_finite() or dec <= 0:
        raise TaskValidationError(f"{field_name} must be a finite number > 0.")
    return dec


def decimal_places(dec: Decimal) -> int:
    """Return number of fractional decimal digits (capped at MAX_AUTO_DECIMAL_PLACES)."""
    exp = dec.normalize().as_tuple().exponent
    if not isinstance(exp, int) or exp >= 0:
        return 0
    return min(-exp, MAX_AUTO_DECIMAL_PLACES)


def ticks_to_time(ticks: int, step: Decimal) -> float | int:
    """Convert integer simulation ticks back to an int or clean float."""
    val = Decimal(ticks) * step
    if val == val.to_integral_value():
        return int(val)
    return float(val.normalize())


# ---------------------------------------------------------------------------
# Task & Job Models
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Task:
    """Periodic task T_i = (C_i, P_i, D_i) normalized to integer simulation ticks."""

    id: int
    name: str
    execution_ticks: int
    period_ticks: int
    deadline_ticks: int
    step: Decimal

    @property
    def execution_time(self) -> float | int:
        return ticks_to_time(self.execution_ticks, self.step)

    @property
    def period(self) -> float | int:
        return ticks_to_time(self.period_ticks, self.step)

    @property
    def deadline(self) -> float | int:
        return ticks_to_time(self.deadline_ticks, self.step)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "execution_time": self.execution_time,
            "period": self.period,
            "deadline": self.deadline,
            "execution_ticks": self.execution_ticks,
            "period_ticks": self.period_ticks,
            "deadline_ticks": self.deadline_ticks,
            "utilization": round(self.execution_ticks / self.period_ticks, 6),
        }


@dataclass
class Job:
    """Single periodic job release J_{i,j}."""

    job_id: str
    task_id: int
    task_name: str
    instance: int
    arrival_tick: int
    execution_ticks: int
    period_ticks: int
    relative_deadline_ticks: int
    absolute_deadline_ticks: int

    remaining_ticks: int = field(init=False)
    completion_tick: Optional[int] = field(default=None, init=False)
    missed_deadline: bool = field(default=False, init=False)
    missed_at_tick: Optional[int] = field(default=None, init=False)
    dropped: bool = field(default=False, init=False)
    dropped_at_tick: Optional[int] = field(default=None, init=False)
    drop_reason: Optional[str] = field(default=None, init=False)
    status: str = field(default=JOB_STATUS_PENDING, init=False)

    def __post_init__(self) -> None:
        self.remaining_ticks = self.execution_ticks

    def clone(self) -> "Job":
        return Job(
            job_id=self.job_id,
            task_id=self.task_id,
            task_name=self.task_name,
            instance=self.instance,
            arrival_tick=self.arrival_tick,
            execution_ticks=self.execution_ticks,
            period_ticks=self.period_ticks,
            relative_deadline_ticks=self.relative_deadline_ticks,
            absolute_deadline_ticks=self.absolute_deadline_ticks,
        )

    def to_dict(self, step: Decimal) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "task_id": self.task_id,
            "task_name": self.task_name,
            "instance": self.instance,
            "arrival_time": ticks_to_time(self.arrival_tick, step),
            "execution_time": ticks_to_time(self.execution_ticks, step),
            "period": ticks_to_time(self.period_ticks, step),
            "relative_deadline": ticks_to_time(self.relative_deadline_ticks, step),
            "absolute_deadline": ticks_to_time(self.absolute_deadline_ticks, step),
            "remaining_time": ticks_to_time(self.remaining_ticks, step),
            "completion_time": (
                ticks_to_time(self.completion_tick, step)
                if self.completion_tick is not None
                else None
            ),
            "missed_deadline": self.missed_deadline,
            "missed_at": (
                ticks_to_time(self.missed_at_tick, step)
                if self.missed_at_tick is not None
                else None
            ),
            "dropped": self.dropped,
            "dropped_at": (
                ticks_to_time(self.dropped_at_tick, step)
                if self.dropped_at_tick is not None
                else None
            ),
            "drop_reason": self.drop_reason,
            "status": self.status,
        }


@dataclass
class ExecutionSegment:
    """Contiguous CPU execution interval [start_tick, end_tick) for one job."""

    job_id: str
    task_id: int
    start_tick: int
    end_tick: int
    remaining_after_ticks: int

    def to_dict(self, step: Decimal, job_map: dict[str, Job]) -> dict[str, Any]:
        job = job_map[self.job_id]
        return {
            "job_id": self.job_id,
            "task_id": self.task_id,
            "task_name": job.task_name,
            "start_time": ticks_to_time(self.start_tick, step),
            "end_time": ticks_to_time(self.end_tick, step),
            "duration": ticks_to_time(self.end_tick - self.start_tick, step),
            "arrival_time": ticks_to_time(job.arrival_tick, step),
            "absolute_deadline": ticks_to_time(job.absolute_deadline_ticks, step),
            "execution_time": ticks_to_time(job.execution_ticks, step),
            "remaining_time": ticks_to_time(self.remaining_after_ticks, step),
            "completion_status": job.status,
            "completion_time": (
                ticks_to_time(job.completion_tick, step)
                if job.completion_tick is not None
                else None
            ),
        }


@dataclass
class AlgorithmResult:
    """Complete raw schedule returned by a scheduler over [0, hyperperiod_ticks)."""

    algorithm: str
    hyperperiod_ticks: int
    jobs: list[Job]
    segments: list[ExecutionSegment]
    preemptions: int
    busy_ticks: int
    idle_ticks: int
    optimization_mode: Optional[str] = None
    is_optimal: Optional[bool] = None
    decision_log: list[dict[str, Any]] = field(default_factory=list)


def normalize_tasks(
    raw_tasks: Iterable[dict[str, Any]],
    time_precision: Optional[Any] = None,
    max_jobs: int = DEFAULT_MAX_JOBS,
) -> tuple[list[Task], Decimal, int]:
    """Validate raw task dicts, normalize to integer ticks, and compute LCM hyperperiod."""
    parsed: list[tuple[int, str, Decimal, Decimal, Decimal]] = []
    seen_ids: set[int] = set()

    for idx, item in enumerate(raw_tasks, start=1):
        if not isinstance(item, dict):
            raise TaskValidationError("Each task must be a JSON object.")

        raw_id = item.get("id", idx)
        try:
            task_id = int(raw_id)
        except (TypeError, ValueError) as exc:
            raise TaskValidationError(f"Invalid task ID: {raw_id!r}") from exc
        if task_id < 1:
            raise TaskValidationError(f"Task ID must be >= 1, got {task_id}.")
        if task_id in seen_ids:
            raise TaskValidationError(f"Duplicate task ID T{task_id}.")
        seen_ids.add(task_id)

        c_dec = parse_positive_decimal(item.get("execution_time"), f"Task T{task_id} execution time")
        p_dec = parse_positive_decimal(item.get("period"), f"Task T{task_id} period")
        raw_d = item.get("deadline")
        d_dec = (
            p_dec
            if raw_d is None or (isinstance(raw_d, str) and raw_d.strip() == "")
            else parse_positive_decimal(raw_d, f"Task T{task_id} deadline")
        )
        name = str(item.get("name") or f"T{task_id}").strip() or f"T{task_id}"
        parsed.append((task_id, name, c_dec, p_dec, d_dec))

    if not parsed:
        raise TaskValidationError("At least one periodic task is required.")

    if time_precision is None or str(time_precision).strip().lower() in ("", "auto"):
        max_dp = max(
            max(decimal_places(c), decimal_places(p), decimal_places(d))
            for _, _, c, p, d in parsed
        )
        step = Decimal(10) ** (-max_dp)
    else:
        step = parse_positive_decimal(time_precision, "Time precision")

    tasks: list[Task] = []
    for task_id, name, c_dec, p_dec, d_dec in parsed:
        c_t = int((c_dec / step).to_integral_value(rounding=ROUND_HALF_UP))
        p_t = int((p_dec / step).to_integral_value(rounding=ROUND_HALF_UP))
        d_t = int((d_dec / step).to_integral_value(rounding=ROUND_HALF_UP))
        if c_t <= 0 or p_t <= 0 or d_t <= 0:
            raise TaskValidationError(
                f"Task {name} parameters must remain > 0 at precision {step}."
            )
        tasks.append(Task(task_id, name, c_t, p_t, d_t, step))

    hyperperiod_ticks = math.lcm(*(t.period_ticks for t in tasks))
    total_jobs = sum((hyperperiod_ticks + t.period_ticks - 1) // t.period_ticks for t in tasks)
    if total_jobs > max_jobs:
        raise TaskValidationError(
            f"Hyperperiod ({ticks_to_time(hyperperiod_ticks, step)}) generates {total_jobs} jobs, "
            f"exceeding limit of {max_jobs}."
        )

    return tasks, step, hyperperiod_ticks


def generate_jobs(tasks: Sequence[Task], hyperperiod_ticks: int) -> list[Job]:
    """Generate all periodic jobs J_{i,j} with arrival in [0, hyperperiod_ticks)."""
    jobs: list[Job] = []
    for task in tasks:
        instance = 1
        while (arrival := (instance - 1) * task.period_ticks) < hyperperiod_ticks:
            jobs.append(
                Job(
                    job_id=f"T{task.id}_{instance}",
                    task_id=task.id,
                    task_name=task.name,
                    instance=instance,
                    arrival_tick=arrival,
                    execution_ticks=task.execution_ticks,
                    period_ticks=task.period_ticks,
                    relative_deadline_ticks=task.deadline_ticks,
                    absolute_deadline_ticks=arrival + task.deadline_ticks,
                )
            )
            instance += 1

    jobs.sort(key=lambda j: (j.arrival_tick, j.task_id, j.instance))
    return jobs


def _add_segment(
    segments: list[ExecutionSegment], job: Job, start_tick: int, end_tick: int
) -> None:
    """Append an execution slice, merging with the previous slice if uninterrupted."""
    if end_tick <= start_tick:
        return
    if segments and segments[-1].job_id == job.job_id and segments[-1].end_tick == start_tick:
        segments[-1].end_tick = end_tick
        segments[-1].remaining_after_ticks = job.remaining_ticks
    else:
        segments.append(
            ExecutionSegment(
                job_id=job.job_id,
                task_id=job.task_id,
                start_tick=start_tick,
                end_tick=end_tick,
                remaining_after_ticks=job.remaining_ticks,
            )
        )


# ---------------------------------------------------------------------------
# Policy-Based Job Extractor
# ---------------------------------------------------------------------------

def pick_next_job(
    ready_jobs: Sequence[Job],
    policy: str,
    running_job: Optional[Job] = None,
    candidate_pool: Optional[Sequence[Job]] = None,
) -> Optional[Job]:
    """Select the next job to run from `ready_jobs` using the algorithm's policy.

    - RM  : Shortest period first (tie-break: keep running_job, then smaller task_id).
    - EDF : Earliest absolute deadline first (tie-break: keep running_job, then smaller task_id).
    - MTS : Among safe jobs in `candidate_pool`, shortest remaining time first
            (completes more jobs earlier), then EDF, then RM.
    """
    if not ready_jobs:
        return None

    algo = policy.upper()
    if algo == "RM":
        return min(
            ready_jobs,
            key=lambda j: (j.period_ticks, 0 if j is running_job else 1, j.task_id, j.instance),
        )
    if algo == "EDF":
        return min(
            ready_jobs,
            key=lambda j: (
                j.absolute_deadline_ticks,
                0 if j is running_job else 1,
                j.task_id,
                j.instance,
            ),
        )
    if algo == "MTS":
        pool = candidate_pool if candidate_pool else ready_jobs
        return min(
            pool,
            key=lambda j: (
                j.remaining_ticks,
                j.absolute_deadline_ticks,
                j.period_ticks,
                0 if j is running_job else 1,
                j.task_id,
                j.instance,
            ),
        )
    raise ValueError(f"Unknown scheduling policy: {policy!r}")


# ---------------------------------------------------------------------------
# 3 Schedulers: RM, EDF, and MTS
# ---------------------------------------------------------------------------

def _simulate_standard_policy(
    jobs: Sequence[Job], hyperperiod_ticks: int, policy: str
) -> AlgorithmResult:
    """Event-driven single-CPU simulation loop for RM and EDF."""
    sim_jobs = [j.clone() for j in jobs]
    sim_jobs.sort(key=lambda j: (j.arrival_tick, j.task_id, j.instance))

    ready_jobs: list[Job] = []
    segments: list[ExecutionSegment] = []
    running_job: Optional[Job] = None
    next_idx = 0
    t = 0
    preemptions = 0
    busy_ticks = 0
    idle_ticks = 0

    while True:
        # 1. Process completed job.
        if running_job is not None and running_job.remaining_ticks == 0:
            running_job.completion_tick = t
            running_job.status = (
                JOB_STATUS_MISSED if running_job.missed_deadline else JOB_STATUS_COMPLETED
            )
            ready_jobs.remove(running_job)
            running_job = None

        # 2. Release newly arriving jobs.
        while next_idx < len(sim_jobs) and sim_jobs[next_idx].arrival_tick == t:
            ready_jobs.append(sim_jobs[next_idx])
            next_idx += 1

        # 3. Check deadlines.
        for job in ready_jobs:
            if not job.missed_deadline and job.absolute_deadline_ticks == t:
                job.missed_deadline = True
                job.missed_at_tick = t
                job.status = JOB_STATUS_MISSED

        if t >= hyperperiod_ticks:
            for job in ready_jobs:
                if not job.missed_deadline:
                    job.status = JOB_STATUS_PENDING
            break

        # 4. Select next job according to policy.
        prev_running = running_job
        running_job = pick_next_job(ready_jobs, policy, running_job=prev_running)
        if prev_running is not None and running_job is not None and prev_running is not running_job:
            preemptions += 1

        # Jump to the earliest upcoming event.
        candidates = [hyperperiod_ticks]
        if next_idx < len(sim_jobs):
            candidates.append(sim_jobs[next_idx].arrival_tick)
        for job in ready_jobs:
            if not job.missed_deadline and job.absolute_deadline_ticks > t:
                candidates.append(job.absolute_deadline_ticks)
        if running_job is not None:
            candidates.append(t + running_job.remaining_ticks)

        next_t = min(candidates)
        dt = next_t - t
        if running_job is not None:
            running_job.remaining_ticks -= dt
            busy_ticks += dt
            _add_segment(segments, running_job, t, next_t)
        else:
            idle_ticks += dt
        t = next_t

    return AlgorithmResult(
        algorithm=policy,
        hyperperiod_ticks=hyperperiod_ticks,
        jobs=sim_jobs,
        segments=segments,
        preemptions=preemptions,
        busy_ticks=busy_ticks,
        idle_ticks=idle_ticks,
    )


def schedule_rm(jobs: Sequence[Job], hyperperiod_ticks: int) -> AlgorithmResult:
    """Rate Monotonic (RM) Scheduler — preemptive fixed priority by shortest period."""
    return _simulate_standard_policy(jobs, hyperperiod_ticks, policy="RM")


def schedule_edf(jobs: Sequence[Job], hyperperiod_ticks: int) -> AlgorithmResult:
    """Earliest Deadline First (EDF) Scheduler — preemptive dynamic priority."""
    return _simulate_standard_policy(jobs, hyperperiod_ticks, policy="EDF")


def _eff_deadline(job: Job, hyperperiod_ticks: int) -> int:
    return min(job.absolute_deadline_ticks, hyperperiod_ticks)


def _is_edf_feasible(
    jobs: Sequence[Job],
    hyperperiod_ticks: int,
    active_states: Optional[list[tuple[Job, int]]] = None,
    start_tick: int = 0,
) -> bool:
    """Return True iff all jobs (plus optional active states) can meet their deadlines under EDF."""
    future = []
    ready_heap: list[tuple[int, int, int, int, int]] = []

    for j in jobs:
        eff_d = _eff_deadline(j, hyperperiod_ticks)
        if j.arrival_tick + j.execution_ticks > eff_d:
            return False
        future.append((j.arrival_tick, j.execution_ticks, eff_d, j.period_ticks, j.task_id, j.instance))

    if active_states:
        for j, rem in active_states:
            if rem <= 0:
                continue
            eff_d = _eff_deadline(j, hyperperiod_ticks)
            if start_tick + rem > eff_d:
                return False
            heapq.heappush(ready_heap, (eff_d, j.period_ticks, j.task_id, j.instance, rem))

    future.sort(key=lambda x: x[0])
    idx = 0
    t = start_tick

    while idx < len(future) and future[idx][0] <= t:
        _, rem, d, p, tid, inst = future[idx]
        heapq.heappush(ready_heap, (d, p, tid, inst, rem))
        idx += 1

    while ready_heap or idx < len(future):
        if not ready_heap:
            t = max(t, future[idx][0])
            while idx < len(future) and future[idx][0] <= t:
                _, rem, d, p, tid, inst = future[idx]
                heapq.heappush(ready_heap, (d, p, tid, inst, rem))
                idx += 1

        d, p, tid, inst, rem = heapq.heappop(ready_heap)
        if t + rem > d:
            return False

        if idx < len(future) and t + rem > future[idx][0]:
            next_arr = future[idx][0]
            heapq.heappush(ready_heap, (d, p, tid, inst, rem - (next_arr - t)))
            t = next_arr
            while idx < len(future) and future[idx][0] <= t:
                _, f_rem, f_d, f_p, f_tid, f_inst = future[idx]
                heapq.heappush(ready_heap, (f_d, f_p, f_tid, f_inst, f_rem))
                idx += 1
        else:
            t += rem

    return True


def _schedule_selected_mts_subset(
    subset: Sequence[Job], hyperperiod_ticks: int
) -> tuple[list[ExecutionSegment], dict[str, int], tuple[Any, ...]]:
    """Schedule a feasible subset of jobs using `pick_next_job(..., 'MTS')`."""
    if not subset:
        return [], {}, ((), ())

    ordered = sorted((j.clone() for j in subset), key=lambda j: (j.arrival_tick, j.task_id, j.instance))
    ready: list[Job] = []
    segments: list[ExecutionSegment] = []
    completions: dict[str, int] = {}

    idx = 0
    t = ordered[0].arrival_tick
    running_job: Optional[Job] = None

    while ready or idx < len(ordered):
        while idx < len(ordered) and ordered[idx].arrival_tick <= t:
            ready.append(ordered[idx])
            idx += 1

        if not ready:
            t = ordered[idx].arrival_tick
            running_job = None
            continue

        next_arr = ordered[idx].arrival_tick if idx < len(ordered) else None

        if len(ready) == 1:
            chosen = ready[0]
        else:
            safe_candidates: list[Job] = []
            future_slice = ordered[idx:]
            for cand in ready:
                dt = cand.remaining_ticks if next_arr is None else min(cand.remaining_ticks, next_arr - t)
                if t + dt > _eff_deadline(cand, hyperperiod_ticks):
                    continue
                states = [
                    (other, other.remaining_ticks - dt if other is cand else other.remaining_ticks)
                    for other in ready
                ]
                if _is_edf_feasible(future_slice, hyperperiod_ticks, states, start_tick=t + dt):
                    safe_candidates.append(cand)

            chosen = pick_next_job(
                ready,
                "MTS",
                running_job=running_job,
                candidate_pool=safe_candidates or ready,
            )

        assert chosen is not None
        dt = chosen.remaining_ticks if next_arr is None else min(chosen.remaining_ticks, next_arr - t)
        next_t = t + dt
        chosen.remaining_ticks -= dt
        _add_segment(segments, chosen, t, next_t)

        if chosen.remaining_ticks == 0:
            completions[chosen.job_id] = next_t
            ready.remove(chosen)
            running_job = None
        else:
            running_job = chosen

        t = next_t

    sorted_times = tuple(sorted(completions.values()))
    tie_sig = tuple(
        sorted(
            (completions[j.job_id], j.absolute_deadline_ticks, j.period_ticks, j.task_id, j.instance)
            for j in ordered
        )
    )
    return segments, completions, (sorted_times, tie_sig)


def _mts_heuristic_block(
    block: Sequence[Job], hyperperiod_ticks: int
) -> tuple[list[Job], list[ExecutionSegment], dict[str, int], tuple[Any, ...]]:
    """Fast heuristic subset selection (Moore-Hodgson swap + SJF greedy)."""
    by_deadline = sorted(
        block,
        key=lambda j: (_eff_deadline(j, hyperperiod_ticks), j.execution_ticks, j.arrival_tick, j.task_id, j.instance),
    )

    mh_list: list[Job] = []
    for job in by_deadline:
        if _is_edf_feasible(mh_list + [job], hyperperiod_ticks):
            mh_list.append(job)
        else:
            longer = sorted(
                (x for x in mh_list if x.execution_ticks > job.execution_ticks),
                key=lambda x: -x.execution_ticks,
            )
            for victim in longer[:4]:
                trial = [x for x in mh_list if x is not victim] + [job]
                if _is_edf_feasible(trial, hyperperiod_ticks):
                    mh_list = trial
                    break

    by_exec = sorted(
        block,
        key=lambda j: (j.execution_ticks, _eff_deadline(j, hyperperiod_ticks), j.arrival_tick, j.task_id, j.instance),
    )
    sjf_list: list[Job] = []
    for job in by_exec:
        if _is_edf_feasible(sjf_list + [job], hyperperiod_ticks):
            sjf_list.append(job)

    best_subset: list[Job] = []
    best_pack: Optional[tuple[list[ExecutionSegment], dict[str, int], tuple[Any, ...]]] = None
    seen: set[frozenset[str]] = set()

    for cand in (mh_list, sjf_list):
        key = frozenset(j.job_id for j in cand)
        if key in seen:
            continue
        seen.add(key)
        pack = _schedule_selected_mts_subset(cand, hyperperiod_ticks)
        if best_pack is None or len(cand) > len(best_subset) or (
            len(cand) == len(best_subset) and pack[2] < best_pack[2]
        ):
            best_subset = cand
            best_pack = pack

    assert best_pack is not None
    return best_subset, best_pack[0], best_pack[1], best_pack[2]


def _mts_solve_block(
    block: Sequence[Job],
    hyperperiod_ticks: int,
    max_nodes: int,
    deadline_monotonic: float,
) -> tuple[list[Job], list[ExecutionSegment], dict[str, int], bool, int]:
    """Exact branch-and-bound on one independent block, seeded with heuristic."""
    if _is_edf_feasible(block, hyperperiod_ticks):
        segs, comps, _ = _schedule_selected_mts_subset(block, hyperperiod_ticks)
        return list(block), segs, comps, True, 1

    best_subset, best_segs, best_comps, best_tie = _mts_heuristic_block(block, hyperperiod_ticks)
    ordered = sorted(
        block,
        key=lambda j: (_eff_deadline(j, hyperperiod_ticks), j.execution_ticks, j.arrival_tick, j.task_id, j.instance),
    )
    m = len(ordered)
    nodes = 0
    hit_limit = False

    def search(idx: int, accepted: list[Job], used_work: int, min_arr: int, max_dl: int) -> None:
        nonlocal best_subset, best_segs, best_comps, best_tie, nodes, hit_limit
        if hit_limit:
            return

        nodes += 1
        if nodes >= max_nodes or (nodes & 127 == 0 and time.monotonic() >= deadline_monotonic):
            hit_limit = True
            return

        if idx == m:
            if len(accepted) > len(best_subset):
                segs, comps, tie = _schedule_selected_mts_subset(accepted, hyperperiod_ticks)
                best_subset, best_segs, best_comps, best_tie = list(accepted), segs, comps, tie
            elif len(accepted) == len(best_subset) and accepted:
                segs, comps, tie = _schedule_selected_mts_subset(accepted, hyperperiod_ticks)
                if tie < best_tie:
                    best_subset, best_segs, best_comps, best_tie = list(accepted), segs, comps, tie
            return

        if len(accepted) + (m - idx) < len(best_subset):
            return

        rem_jobs = ordered[idx:]
        window_avail = (
            max(max_dl, max(_eff_deadline(j, hyperperiod_ticks) for j in rem_jobs))
            - min(min_arr, min(j.arrival_tick for j in rem_jobs))
        ) - used_work
        can_fit = 0
        acc = 0
        for w in sorted(j.execution_ticks for j in rem_jobs):
            if acc + w <= window_avail:
                acc += w
                can_fit += 1
            else:
                break
        if len(accepted) + can_fit < len(best_subset):
            return

        job = ordered[idx]
        if _is_edf_feasible(accepted + [job], hyperperiod_ticks):
            search(
                idx + 1,
                accepted + [job],
                used_work + job.execution_ticks,
                min(min_arr, job.arrival_tick),
                max(max_dl, _eff_deadline(job, hyperperiod_ticks)),
            )
            if hit_limit:
                return

        search(idx + 1, accepted, used_work, min_arr, max_dl)

    search(0, [], 0, 10**18, 0)
    return best_subset, best_segs, best_comps, not hit_limit, nodes


def schedule_mts(
    jobs: Sequence[Job],
    hyperperiod_ticks: int,
    max_nodes: int = 80_000,
    time_limit_sec: float = 1.2,
    step: Decimal = Decimal(1),
) -> AlgorithmResult:
    """Maximum Throughput Scheduler (MTS) — maximizes on-time job completions."""
    sim_jobs = [j.clone() for j in jobs]
    sim_jobs.sort(key=lambda j: (j.arrival_tick, j.task_id, j.instance))

    completable = [
        j for j in sim_jobs if j.arrival_tick + j.execution_ticks <= _eff_deadline(j, hyperperiod_ticks)
    ]

    blocks: list[list[Job]] = []
    cur_block: list[Job] = []
    cur_max_dl = -1
    for job in completable:
        eff_d = _eff_deadline(job, hyperperiod_ticks)
        if cur_block and job.arrival_tick >= cur_max_dl:
            blocks.append(cur_block)
            cur_block = [job]
            cur_max_dl = eff_d
        else:
            cur_block.append(job)
            cur_max_dl = max(cur_max_dl, eff_d)
    if cur_block:
        blocks.append(cur_block)

    deadline_mono = time.monotonic() + time_limit_sec
    rem_nodes = max_nodes
    all_exact = True
    selected_ids: set[str] = set()
    raw_segments: list[ExecutionSegment] = []
    completion_map: dict[str, int] = {}

    for block in blocks:
        sel, segs, comps, is_exact, used = _mts_solve_block(
            block, hyperperiod_ticks, max(1, rem_nodes), deadline_mono
        )
        rem_nodes = max(1, rem_nodes - used)
        if not is_exact:
            all_exact = False
        selected_ids.update(j.job_id for j in sel)
        raw_segments.extend(segs)
        completion_map.update(comps)

    raw_segments.sort(key=lambda s: (s.start_tick, s.end_tick))
    merged_segments: list[ExecutionSegment] = []
    job_by_id = {j.job_id: j for j in sim_jobs}

    for seg in raw_segments:
        job = job_by_id[seg.job_id]
        job.remaining_ticks -= (seg.end_tick - seg.start_tick)
        _add_segment(merged_segments, job, seg.start_tick, seg.end_tick)

    preemptions = 0
    decision_log: list[dict[str, Any]] = []
    for i in range(1, len(merged_segments)):
        prev_s, curr_s = merged_segments[i - 1], merged_segments[i]
        if (
            prev_s.end_tick == curr_s.start_tick
            and prev_s.job_id != curr_s.job_id
            and prev_s.remaining_after_ticks > 0
        ):
            preemptions += 1
            pj, cj = job_by_id[prev_s.job_id], job_by_id[curr_s.job_id]
            decision_log.append(
                {
                    "type": "preemption",
                    "tick": curr_s.start_tick,
                    "time": ticks_to_time(curr_s.start_tick, step),
                    "job_id": cj.job_id,
                    "preempted_job_id": pj.job_id,
                    "reason": (
                        f"{cj.job_id} (deadline {ticks_to_time(cj.absolute_deadline_ticks, step)}, "
                        f"exec {ticks_to_time(cj.execution_ticks, step)}) preempted {pj.job_id} "
                        f"at t={ticks_to_time(curr_s.start_tick, step)} to maximize throughput."
                    ),
                }
            )

    selected_objs = [j for j in sim_jobs if j.job_id in selected_ids]
    for job in sim_jobs:
        if job.job_id in selected_ids:
            job.completion_tick = completion_map[job.job_id]
            job.remaining_ticks = 0
            job.status = JOB_STATUS_COMPLETED
        else:
            job.dropped = True
            job.dropped_at_tick = job.arrival_tick
            job.status = JOB_STATUS_DROPPED
            eff_d = _eff_deadline(job, hyperperiod_ticks)
            conflicts = [
                sj for sj in selected_objs
                if sj.arrival_tick < eff_d and _eff_deadline(sj, hyperperiod_ticks) > job.arrival_tick
            ]
            if job.arrival_tick + job.execution_ticks > eff_d:
                reason = (
                    f"Cannot finish within available window [{ticks_to_time(job.arrival_tick, step)}, "
                    f"{ticks_to_time(eff_d, step)})."
                )
            elif conflicts:
                names = ", ".join(c.job_id for c in conflicts[:4])
                if len(conflicts) > 4:
                    names += f" (+{len(conflicts) - 4} more)"
                mode_lbl = "exact optimal" if all_exact else "heuristic"
                reason = (
                    f"Dropping this job allows {len(conflicts)} other job(s) ({names}) "
                    f"to meet their deadlines in the {mode_lbl} schedule."
                )
            else:
                reason = "Completing this job is not part of the selected maximum-throughput schedule."
            job.drop_reason = reason
            decision_log.append(
                {
                    "type": "drop",
                    "tick": job.arrival_tick,
                    "time": ticks_to_time(job.arrival_tick, step),
                    "job_id": job.job_id,
                    "preempted_job_id": None,
                    "reason": reason,
                }
            )

    decision_log.sort(key=lambda d: (d["tick"], 0 if d["type"] == "drop" else 1, d["job_id"]))
    busy_ticks = sum(s.end_tick - s.start_tick for s in merged_segments)

    return AlgorithmResult(
        algorithm="MTS",
        hyperperiod_ticks=hyperperiod_ticks,
        jobs=sim_jobs,
        segments=merged_segments,
        preemptions=preemptions,
        busy_ticks=busy_ticks,
        idle_ticks=hyperperiod_ticks - busy_ticks,
        optimization_mode="exact" if all_exact else "heuristic",
        is_optimal=all_exact,
        decision_log=decision_log,
    )
