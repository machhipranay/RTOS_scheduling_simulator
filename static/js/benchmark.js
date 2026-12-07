/* Randomized Benchmarking UI & Polling Controller */

window.BenchmarkController = (() => {
  let activeJobId = null;
  let pollTimer = null;

  function setError(msg) {
    if (window.showAppAlert) {
      window.showAppAlert(msg, "error");
    }
  }

  function clearError() {
    if (window.clearAppAlert) {
      window.clearAppAlert();
    }
  }

  function setRunningUI(running) {
    document.getElementById("btn-start-bench").disabled = running;
    document.getElementById("btn-cancel-bench").classList.toggle("hidden", !running);
    document.getElementById("bench-progress-wrap").classList.toggle("hidden", !running && !activeJobId);
  }

  function updateProgress(status) {
    const textEl = document.getElementById("bench-progress-text");
    const solverEl = document.getElementById("bench-solver-live");
    const barEl = document.getElementById("bench-progress-bar");

    textEl.textContent = `Running benchmark: ${status.completed_sets} / ${status.total_sets} (${status.progress_pct}%)`;
    solverEl.textContent = `Exact MTS: ${status.exact_mts_count} | Heuristic MTS: ${status.heuristic_mts_count}`;
    barEl.style.width = `${status.progress_pct}%`;
  }

  function renderResults(res) {
    document.getElementById("bench-results").classList.remove("hidden");

    const kpiRow = document.getElementById("bench-summary-cards");
    const solver = res.mts_solver_breakdown;
    kpiRow.innerHTML = `
      <div class="bench-kpi">
        <div class="bench-kpi-label">Task Sets Evaluated</div>
        <div class="bench-kpi-val">${res.total_sets}</div>
      </div>
      <div class="bench-kpi">
        <div class="bench-kpi-label">MTS Wins / EDF / RM</div>
        <div class="bench-kpi-val">${res.wins.MTS} / ${res.wins.EDF} / ${res.wins.RM}</div>
      </div>
      <div class="bench-kpi">
        <div class="bench-kpi-label">Ties</div>
        <div class="bench-kpi-val">${res.ties}</div>
      </div>
      <div class="bench-kpi">
        <div class="bench-kpi-label">MTS Exact Optimal</div>
        <div class="bench-kpi-val">${solver.exact_count} / ${res.total_sets}</div>
      </div>
      <div class="bench-kpi">
        <div class="bench-kpi-label">MTS Heuristic Fallback</div>
        <div class="bench-kpi-val">${solver.heuristic_count} / ${res.total_sets}</div>
      </div>
    `;

    const tbody = document.getElementById("bench-table-body");
    const algos = ["RM", "EDF", "MTS"];
    tbody.innerHTML = algos
      .map((a) => {
        const s = res.averages[a];
        const droppedCell = s.avg_dropped_jobs === null ? "N/A" : s.avg_dropped_jobs;
        return `
          <tr>
            <td><strong>${a}</strong></td>
            <td class="num">${s.avg_completed_jobs}</td>
            <td class="num">${s.avg_missed_jobs}</td>
            <td class="num">${droppedCell}</td>
            <td class="num">${s.avg_throughput}</td>
            <td class="num">${s.avg_cpu_utilization}%</td>
            <td class="num">${s.avg_preemptions}</td>
            <td class="num">${res.wins[a]}</td>
          </tr>
        `;
      })
      .join("");

    window.SimCharts.renderBenchmarkCharts(res);
  }

  async function pollStatus() {
    if (!activeJobId) return;
    try {
      const resp = await fetch(`/api/benchmark/${activeJobId}/status`);
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.error || "Failed to query benchmark status.");
      }

      updateProgress(data);

      if (data.status === "completed") {
        stopPolling();
        setRunningUI(false);
        renderResults(data.result);
      } else if (data.status === "failed" || data.status === "cancelled") {
        stopPolling();
        setRunningUI(false);
        if (data.error) setError(data.error);
      } else {
        pollTimer = window.setTimeout(pollStatus, 250);
      }
    } catch (err) {
      stopPolling();
      setRunningUI(false);
      setError(err.message);
    }
  }

  function stopPolling() {
    if (pollTimer !== null) {
      window.clearTimeout(pollTimer);
      pollTimer = null;
    }
  }

  async function startBenchmark(event) {
    event.preventDefault();
    clearError();
    stopPolling();

    const payload = {
      num_sets: document.getElementById("bench-sets").value,
      num_tasks: document.getElementById("bench-tasks").value,
      min_exec: document.getElementById("bench-min-exec").value,
      max_exec: document.getElementById("bench-max-exec").value,
      min_period: document.getElementById("bench-min-period").value,
      max_period: document.getElementById("bench-max-period").value,
      target_utilization: document.getElementById("bench-util").value,
      target_utilization_max: document.getElementById("bench-util-max").value || null,
      deadline_mode: document.getElementById("bench-mode").value,
      seed: document.getElementById("bench-seed").value || null,
      time_precision: document.getElementById("input-precision").value,
    };

    try {
      const resp = await fetch("/api/benchmark/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.error || "Invalid benchmark configuration.");
      }

      activeJobId = data.job_id;
      document.getElementById("bench-results").classList.add("hidden");
      setRunningUI(true);
      updateProgress({
        completed_sets: 0,
        total_sets: Number(payload.num_sets),
        progress_pct: 0,
        exact_mts_count: 0,
        heuristic_mts_count: 0,
      });
      pollStatus();
    } catch (err) {
      setError(err.message);
    }
  }

  async function cancelBenchmark() {
    if (!activeJobId) return;
    try {
      await fetch(`/api/benchmark/${activeJobId}/cancel`, { method: "POST" });
    } catch {
      // Ignore network error during cancellation
    }
  }

  function init() {
    document.getElementById("benchmark-form").addEventListener("submit", startBenchmark);
    document.getElementById("btn-cancel-bench").addEventListener("click", cancelBenchmark);
  }

  return { init };
})();
