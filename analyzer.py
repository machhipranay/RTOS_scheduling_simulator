"""Supporting analytics, comparison summary, random task generator, and benchmarking."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import math
import random
import threading
from typing import Any, Callable, Iterable, Optional
import uuid

from scheduler import (
    AlgorithmResult,
    DEFAULT_MAX_JOBS,
    JOB_STATUS_COMPLETED,
    JOB_STATUS_DROPPED,
    JOB_STATUS_MISSED,
    JOB_STATUS_PENDING,
    TaskValidationError,
    decimal_places,
    generate_jobs,
    normalize_tasks,
    parse_positive_decimal,
    schedule_edf,
    schedule_mts,
    schedule_rm,
    ticks_to_time,
)

VALID_DEADLINE_MODES = {"implicit", "constrained", "arbitrary"}


# ---------------------------------------------------------------------------
# Metrics, Comparative Summary & Simulation Runner
# ---------------------------------------------------------------------------

def compute_algorithm_metrics(result: AlgorithmResult, step: Decimal) -> dict[str, Any]:
    """Compute job outcomes, CPU utilization, idle time, and throughput."""
    h_ticks = result.hyperperiod_ticks
    h_val = float(Decimal(h_ticks) * step)

    completed = [j for j in result.jobs if j.status == JOB_STATUS_COMPLETED]
    missed = [j for j in result.jobs if j.status == JOB_STATUS_MISSED]
    dropped = [j for j in result.jobs if j.status == JOB_STATUS_DROPPED]
    pending = [j for j in result.jobs if j.status == JOB_STATUS_PENDING]

    job_map = {j.job_id: j for j in result.jobs}
    stats = {
        "total_jobs": len(result.jobs),
        "completed_jobs": len(completed),
        "missed_jobs": len(missed),
        "dropped_jobs": len(dropped) if result.algorithm == "MTS" else None,
        "dropped_jobs_count": len(dropped),
        "pending_jobs": len(pending),
        "cpu_utilization": round((result.busy_ticks / h_ticks * 100.0) if h_ticks else 0.0, 2),
        "idle_time": ticks_to_time(result.idle_ticks, step),
        "total_execution_time": ticks_to_time(result.busy_ticks, step),
        "preemptions": result.preemptions,
        "throughput": round((len(completed) / h_val) if h_val > 0 else 0.0, 6),
    }

    payload: dict[str, Any] = {
        "algorithm": result.algorithm,
        "statistics": stats,
        "segments": [s.to_dict(step, job_map) for s in result.segments],
        "jobs": [j.to_dict(step) for j in result.jobs],
        "missed_jobs": [
            {
                "job_id": j.job_id,
                "task_id": j.task_id,
                "task_name": j.task_name,
                "arrival_time": ticks_to_time(j.arrival_tick, step),
                "absolute_deadline": ticks_to_time(j.absolute_deadline_ticks, step),
                "actual_completion_time": (
                    ticks_to_time(j.completion_tick, step) if j.completion_tick is not None else None
                ),
                "remaining_execution_time": ticks_to_time(j.remaining_ticks, step),
            }
            for j in missed
        ],
        "dropped_jobs": [
            {
                "job_id": j.job_id,
                "task_id": j.task_id,
                "task_name": j.task_name,
                "arrival_time": ticks_to_time(j.arrival_tick, step),
                "absolute_deadline": ticks_to_time(j.absolute_deadline_ticks, step),
                "execution_time": ticks_to_time(j.execution_ticks, step),
                "dropped_at": ticks_to_time(
                    j.dropped_at_tick if j.dropped_at_tick is not None else j.arrival_tick, step
                ),
                "reason": j.drop_reason or "Not selected in maximum-throughput schedule.",
            }
            for j in dropped
        ],
        "pending_jobs": [
            {
                "job_id": j.job_id,
                "task_id": j.task_id,
                "task_name": j.task_name,
                "arrival_time": ticks_to_time(j.arrival_tick, step),
                "absolute_deadline": ticks_to_time(j.absolute_deadline_ticks, step),
                "remaining_execution_time": ticks_to_time(j.remaining_ticks, step),
            }
            for j in pending
        ],
    }

    if result.algorithm == "MTS":
        payload["optimization_mode"] = result.optimization_mode
        payload["is_optimal"] = result.is_optimal
        payload["decision_log"] = result.decision_log
    return payload


def compute_comparison_summary(
    algo_reports: dict[str, dict[str, Any]], hyperperiod: float | int
) -> dict[str, Any]:
    """Compare RM, EDF, and MTS strictly from actual simulation results."""
    rm_s = algo_reports["RM"]["statistics"]
    edf_s = algo_reports["EDF"]["statistics"]
    mts_s = algo_reports["MTS"]["statistics"]

    comp = {"RM": rm_s["completed_jobs"], "EDF": edf_s["completed_jobs"], "MTS": mts_s["completed_jobs"]}
    max_c = max(comp.values())
    c_winners = [k for k, v in comp.items() if v == max_c]

    tp = {"RM": rm_s["throughput"], "EDF": edf_s["throughput"], "MTS": mts_s["throughput"]}
    max_tp = max(tp.values())
    tp_winners = [k for k, v in tp.items() if abs(v - max_tp) < 1e-12]

    def pct(new_v: int, old_v: int) -> Optional[float]:
        return None if old_v == 0 else round(((new_v - old_v) / old_v) * 100.0, 2)

    if len(c_winners) == 3:
        headline = f"All three algorithms (RM, EDF, MTS) tied with {max_c} completed jobs."
    elif len(c_winners) == 2:
        headline = f"{' and '.join(c_winners)} tied for highest completed jobs ({max_c} jobs)."
    else:
        headline = f"{c_winners[0]} achieved the highest number of completed jobs ({max_c} jobs)."

    return {
        "completed_jobs_winners": c_winners,
        "is_completed_tie": len(c_winners) > 1,
        "max_completed_jobs": max_c,
        "throughput_winners": tp_winners,
        "is_throughput_tie": len(tp_winners) > 1,
        "max_throughput": max_tp,
        "completed_differences": {
            "mts_vs_rm": comp["MTS"] - comp["RM"],
            "mts_vs_edf": comp["MTS"] - comp["EDF"],
            "edf_vs_rm": comp["EDF"] - comp["RM"],
        },
        "mts_percentage_improvement": {
            "over_rm": pct(comp["MTS"], comp["RM"]),
            "over_edf": pct(comp["MTS"], comp["EDF"]),
        },
        "winner_headline": headline,
        "summary_sentence": (
            f"MTS completed {comp['MTS']} jobs, while RM completed {comp['RM']} "
            f"and EDF completed {comp['EDF']} over the same hyperperiod (H = {hyperperiod})."
        ),
    }


def run_simulation(
    raw_tasks: Iterable[dict[str, Any]],
    time_precision: Optional[Any] = None,
    mts_max_nodes: int = 80_000,
    mts_time_limit_sec: float = 1.2,
    max_jobs: int = DEFAULT_MAX_JOBS,
) -> dict[str, Any]:
    """Run RM, EDF, and MTS on the exact same validated task set and hyperperiod."""
    tasks, step, hyperperiod_ticks = normalize_tasks(raw_tasks, time_precision, max_jobs)
    base_jobs = generate_jobs(tasks, hyperperiod_ticks)

    results = {
        "RM": schedule_rm(base_jobs, hyperperiod_ticks),
        "EDF": schedule_edf(base_jobs, hyperperiod_ticks),
        "MTS": schedule_mts(base_jobs, hyperperiod_ticks, mts_max_nodes, mts_time_limit_sec, step),
    }

    h_val = ticks_to_time(hyperperiod_ticks, step)
    reports = {name: compute_algorithm_metrics(res, step) for name, res in results.items()}
    total_util = sum(t.execution_ticks / t.period_ticks for t in tasks)

    return {
        "tasks": [t.to_dict() for t in tasks],
        "hyperperiod": h_val,
        "hyperperiod_ticks": hyperperiod_ticks,
        "time_step": float(step) if step != step.to_integral_value() else int(step),
        "total_jobs_released": len(base_jobs),
        "theoretical_utilization": round(total_util * 100.0, 2),
        "algorithms": reports,
        "comparison": compute_comparison_summary(reports, h_val),
    }


# ---------------------------------------------------------------------------
# Random Task Generator & Benchmarking
# ---------------------------------------------------------------------------

def generate_random_tasks(
    num_tasks: int,
    min_exec: float | str | Decimal,
    max_exec: float | str | Decimal,
    min_period: float | str | Decimal,
    max_period: float | str | Decimal,
    target_utilization: float | str | Decimal,
    deadline_mode: str = "implicit",
    seed: Optional[int | str] = None,
    time_precision: Optional[Any] = None,
    max_jobs: int = DEFAULT_MAX_JOBS,
) -> dict[str, Any]:
    """Generate a reproducible random periodic task set within constraints."""
    try:
        n = int(num_tasks)
    except (TypeError, ValueError) as exc:
        raise TaskValidationError("Number of tasks must be a positive integer.") from exc
    if n < 1 or n > 50:
        raise TaskValidationError("Number of tasks must be between 1 and 50.")

    c_min_d = parse_positive_decimal(min_exec, "Minimum execution time")
    c_max_d = parse_positive_decimal(max_exec, "Maximum execution time")
    p_min_d = parse_positive_decimal(min_period, "Minimum period")
    p_max_d = parse_positive_decimal(max_period, "Maximum period")
    u_target_d = parse_positive_decimal(target_utilization, "Target CPU utilization")

    if c_min_d > c_max_d:
        raise TaskValidationError("Minimum execution time cannot exceed maximum execution time.")
    if p_min_d > p_max_d:
        raise TaskValidationError("Minimum period cannot exceed maximum period.")

    mode = (deadline_mode or "implicit").strip().lower()
    if mode not in VALID_DEADLINE_MODES:
        raise TaskValidationError(f"Invalid deadline mode {deadline_mode!r}.")

    if time_precision is not None and str(time_precision).strip().lower() not in ("", "auto"):
        step = parse_positive_decimal(time_precision, "Time precision")
    else:
        max_dp = max(decimal_places(v) for v in (c_min_d, c_max_d, p_min_d, p_max_d))
        step = Decimal(10) ** (-min(max_dp, 4))

    c_min = max(1, int((c_min_d / step).to_integral_value(rounding=ROUND_HALF_UP)))
    c_max = max(c_min, int((c_max_d / step).to_integral_value(rounding=ROUND_HALF_UP)))
    p_min = max(1, int((p_min_d / step).to_integral_value(rounding=ROUND_HALF_UP)))
    p_max = max(p_min, int((p_max_d / step).to_integral_value(rounding=ROUND_HALF_UP)))

    u_low, u_high = c_min / p_max, c_max / p_min
    u_target = float(u_target_d)
    min_u, max_u = n * u_low, n * u_high
    if u_target < min_u - 1e-6 or u_target > max_u + 1e-6:
        raise TaskValidationError(
            f"Target utilization {u_target:.3f} is outside feasible range [{min_u:.3f}, {max_u:.3f}]."
        )

    resolved_seed = (
        random.SystemRandom().randint(1, 2**31 - 1)
        if seed is None or (isinstance(seed, str) and seed.strip() == "")
        else seed
    )
    rng = random.Random(resolved_seed)
    best: Optional[tuple[list[tuple[int, int, int]], int, float]] = None

    for _ in range(30):
        rem_u = min(max(u_target, min_u), max_u)
        utils = []
        for i in range(n - 1):
            rem_n = n - 1 - i
            lo = max(u_low, rem_u - rem_n * u_high)
            hi = min(u_high, rem_u - rem_n * u_low)
            u_i = rng.uniform(lo, hi) if hi > lo else lo
            utils.append(u_i)
            rem_u -= u_i
        utils.append(min(max(rem_u, u_low), u_high))
        rng.shuffle(utils)

        cp_pairs: list[list[int]] = []
        for u_i in utils:
            p_lo = max(p_min, math.ceil(max(p_min, c_min / max(u_i, 1e-9)) - 1e-9))
            p_hi = min(p_max, math.floor(min(p_max, c_max / max(u_i, 1e-9)) + 1e-9))
            if p_lo > p_hi:
                p_lo, p_hi = p_min, p_max
            p_t = rng.randint(p_lo, p_hi)
            c_t = min(max(int(round(u_i * p_t)), c_min), c_max)
            cp_pairs.append([c_t, p_t])

        for _ in range(n * 8):
            curr_u = sum(c / p for c, p in cp_pairs)
            err = u_target - curr_u
            if abs(err) < 0.005:
                break
            delta = 1 if err > 0 else -1
            for idx in rng.sample(range(n), n):
                c_t, p_t = cp_pairs[idx]
                if c_min <= c_t + delta <= c_max and abs(u_target - (curr_u + delta / p_t)) < abs(err) - 1e-9:
                    cp_pairs[idx][0] += delta
                    break

        h_ticks = math.lcm(*(p for _, p in cp_pairs))
        if sum((h_ticks + p - 1) // p for _, p in cp_pairs) > max_jobs:
            continue

        triples: list[tuple[int, int, int]] = []
        for c_t, p_t in cp_pairs:
            if mode == "implicit":
                d_t = p_t
            elif mode == "constrained":
                d_t = rng.randint(c_t if c_t <= p_t else max(1, p_t // 2), p_t)
            else:
                d_lo = max(1, min(c_t, p_t // 2))
                d_t = rng.randint(d_lo, max(d_lo + 1, int(round(1.5 * p_t))))
            triples.append((c_t, p_t, d_t))

        err = abs(sum(c / p for c, p, _ in triples) - u_target)
        if best is None or err < best[2]:
            best = (triples, h_ticks, err)
        if err <= 0.03:
            break

    if best is None:
        raise TaskValidationError("Could not generate a task set within hyperperiod limits.")

    triples, h_ticks, _ = best
    tasks_out = [
        {
            "id": idx,
            "name": f"T{idx}",
            "execution_time": ticks_to_time(c_t, step),
            "period": ticks_to_time(p_t, step),
            "deadline": ticks_to_time(d_t, step),
            "utilization": c_t / p_t,
        }
        for idx, (c_t, p_t, d_t) in enumerate(triples, start=1)
    ]

    return {
        "tasks": tasks_out,
        "seed": resolved_seed,
        "deadline_mode": mode,
        "hyperperiod": ticks_to_time(h_ticks, step),
        "actual_utilization": round(sum(c / p for c, p, _ in triples), 4),
        "time_step": float(step) if step != step.to_integral_value() else int(step),
    }


def _build_utilization_series(runs: list[dict[str, Any]], max_bins: int = 12) -> list[dict[str, Any]]:
    """Group benchmark runs into sorted utilization points for plotting."""
    if not runs:
        return []
    runs_sorted = sorted(runs, key=lambda r: r["actual_utilization"])
    u_min, u_max = runs_sorted[0]["actual_utilization"], runs_sorted[-1]["actual_utilization"]
    if abs(u_max - u_min) < 1e-6:
        n = len(runs_sorted)
        return [
            {
                "utilization": round(u_min, 3),
                "count": n,
                "rm_avg_completed": round(sum(x["rm_completed"] for x in runs_sorted) / n, 3),
                "edf_avg_completed": round(sum(x["edf_completed"] for x in runs_sorted) / n, 3),
                "mts_avg_completed": round(sum(x["mts_completed"] for x in runs_sorted) / n, 3),
            }
        ]

    bins_n = min(max_bins, max(4, len(runs_sorted) // 5 or 1))
    width = (u_max - u_min) / bins_n
    buckets: list[list[dict[str, Any]]] = [[] for _ in range(bins_n)]
    for r in runs_sorted:
        idx = min(bins_n - 1, int((r["actual_utilization"] - u_min) / width))
        buckets[idx].append(r)

    return [
        {
            "utilization": round(sum(x["actual_utilization"] for x in grp) / len(grp), 3),
            "count": len(grp),
            "rm_avg_completed": round(sum(x["rm_completed"] for x in grp) / len(grp), 3),
            "edf_avg_completed": round(sum(x["edf_completed"] for x in grp) / len(grp), 3),
            "mts_avg_completed": round(sum(x["mts_completed"] for x in grp) / len(grp), 3),
        }
        for grp in buckets
        if grp
    ]


def run_benchmark(
    num_sets: int,
    num_tasks: int,
    min_exec: float | str,
    max_exec: float | str,
    min_period: float | str,
    max_period: float | str,
    target_utilization: float | str,
    deadline_mode: str = "implicit",
    target_utilization_max: Optional[float | str] = None,
    seed: Optional[int | str] = None,
    time_precision: Optional[Any] = None,
    progress_callback: Optional[Callable[[int, int, int, int], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> dict[str, Any]:
    """Run RM, EDF, and MTS over many randomly generated task sets."""
    try:
        total_sets = int(num_sets)
    except (TypeError, ValueError) as exc:
        raise TaskValidationError("Number of task sets must be a positive integer.") from exc
    if total_sets < 1 or total_sets > 1000:
        raise TaskValidationError("Number of task sets must be between 1 and 1000.")

    u_min = float(parse_positive_decimal(target_utilization, "Target utilization"))
    u_max = u_min
    if target_utilization_max is not None and str(target_utilization_max).strip() != "":
        u_max = float(parse_positive_decimal(target_utilization_max, "Max target utilization"))
        if u_max < u_min:
            raise TaskValidationError("Max target utilization cannot be less than target utilization.")

    rng = random.Random(
        seed if seed not in (None, "") else random.SystemRandom().randint(1, 2**31 - 1)
    )
    algos = ("RM", "EDF", "MTS")
    totals = {a: {"completed": 0.0, "missed": 0.0, "dropped": 0.0, "throughput": 0.0, "util": 0.0, "preempt": 0.0} for a in algos}
    wins = {"RM": 0, "EDF": 0, "MTS": 0}
    ties = exact_cnt = heur_cnt = 0
    records: list[dict[str, Any]] = []

    for i in range(total_sets):
        if should_cancel and should_cancel():
            raise TaskValidationError("Benchmark cancelled by user.")

        u_curr = u_min + (u_max - u_min) * (i / (total_sets - 1)) if total_sets > 1 else u_min
        gen = generate_random_tasks(
            num_tasks, min_exec, max_exec, min_period, max_period, round(u_curr, 4),
            deadline_mode=deadline_mode, seed=rng.randint(1, 2**31 - 1),
            time_precision=time_precision, max_jobs=1500,
        )
        sim = run_simulation(gen["tasks"], time_precision=time_precision, mts_max_nodes=25_000, mts_time_limit_sec=0.15, max_jobs=1500)

        if sim["algorithms"]["MTS"]["optimization_mode"] == "exact":
            exact_cnt += 1
        else:
            heur_cnt += 1

        comp = {}
        for a in algos:
            s = sim["algorithms"][a]["statistics"]
            totals[a]["completed"] += s["completed_jobs"]
            totals[a]["missed"] += s["missed_jobs"]
            totals[a]["dropped"] += s["dropped_jobs_count"]
            totals[a]["throughput"] += s["throughput"]
            totals[a]["util"] += s["cpu_utilization"]
            totals[a]["preempt"] += s["preemptions"]
            comp[a] = s["completed_jobs"]

        max_c = max(comp.values())
        top = [a for a, v in comp.items() if v == max_c]
        if len(top) == 1:
            wins[top[0]] += 1
        else:
            ties += 1

        records.append({
            "actual_utilization": gen["actual_utilization"],
            "rm_completed": comp["RM"],
            "edf_completed": comp["EDF"],
            "mts_completed": comp["MTS"],
        })
        if progress_callback:
            progress_callback(i + 1, total_sets, exact_cnt, heur_cnt)

    return {
        "total_sets": total_sets,
        "averages": {
            a: {
                "avg_completed_jobs": round(totals[a]["completed"] / total_sets, 3),
                "avg_missed_jobs": round(totals[a]["missed"] / total_sets, 3),
                "avg_dropped_jobs": round(totals[a]["dropped"] / total_sets, 3) if a == "MTS" else None,
                "avg_throughput": round(totals[a]["throughput"] / total_sets, 6),
                "avg_cpu_utilization": round(totals[a]["util"] / total_sets, 2),
                "avg_preemptions": round(totals[a]["preempt"] / total_sets, 3),
            }
            for a in algos
        },
        "wins": wins,
        "ties": ties,
        "mts_solver_breakdown": {"exact_count": exact_cnt, "heuristic_count": heur_cnt},
        "utilization_series": _build_utilization_series(records),
    }


@dataclass
class _BenchmarkState:
    job_id: str
    total_sets: int
    completed_sets: int = 0
    status: str = "running"
    error: Optional[str] = None
    cancelled: bool = False
    exact_mts_count: int = 0
    heuristic_mts_count: int = 0
    result: Optional[dict[str, Any]] = None


class BenchmarkManager:
    """Runs benchmark jobs in background threads for non-blocking UI progress."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, _BenchmarkState] = {}

    def start(self, params: dict[str, Any]) -> str:
        total_sets = int(params.get("num_sets", 50))
        if total_sets < 1 or total_sets > 1000:
            raise TaskValidationError("Number of task sets must be between 1 and 1000.")

        generate_random_tasks(
            num_tasks=params.get("num_tasks", 4),
            min_exec=params.get("min_exec", 1),
            max_exec=params.get("max_exec", 4),
            min_period=params.get("min_period", 4),
            max_period=params.get("max_period", 16),
            target_utilization=params.get("target_utilization", 1.1),
            deadline_mode=params.get("deadline_mode", "implicit"),
            seed=params.get("seed") or 1,
            time_precision=params.get("time_precision"),
            max_jobs=1500,
        )

        job_id = uuid.uuid4().hex[:12]
        state = _BenchmarkState(job_id=job_id, total_sets=total_sets)
        with self._lock:
            self._jobs[job_id] = state

        def worker() -> None:
            def on_progress(done: int, _tot: int, ex: int, heur: int) -> None:
                with self._lock:
                    state.completed_sets = done
                    state.exact_mts_count = ex
                    state.heuristic_mts_count = heur

            try:
                res = run_benchmark(
                    num_sets=total_sets,
                    num_tasks=params.get("num_tasks", 4),
                    min_exec=params.get("min_exec", 1),
                    max_exec=params.get("max_exec", 4),
                    min_period=params.get("min_period", 4),
                    max_period=params.get("max_period", 16),
                    target_utilization=params.get("target_utilization", 1.1),
                    target_utilization_max=params.get("target_utilization_max"),
                    deadline_mode=params.get("deadline_mode", "implicit"),
                    seed=params.get("seed"),
                    time_precision=params.get("time_precision"),
                    progress_callback=on_progress,
                    should_cancel=lambda: state.cancelled,
                )
                with self._lock:
                    state.result = res
                    state.status = "completed"
            except Exception as exc:
                with self._lock:
                    state.error = str(exc)
                    state.status = "cancelled" if state.cancelled else "failed"

        threading.Thread(target=worker, daemon=True).start()
        return job_id

    def get_status(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            state = self._jobs.get(job_id)
            if state is None:
                return None
            pct = (state.completed_sets / state.total_sets * 100.0) if state.total_sets else 0.0
            return {
                "job_id": state.job_id,
                "status": state.status,
                "completed_sets": state.completed_sets,
                "total_sets": state.total_sets,
                "progress_pct": round(pct, 1),
                "exact_mts_count": state.exact_mts_count,
                "heuristic_mts_count": state.heuristic_mts_count,
                "error": state.error,
                "result": state.result,
            }

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            state = self._jobs.get(job_id)
            if state is None:
                return False
            state.cancelled = True
            return True
