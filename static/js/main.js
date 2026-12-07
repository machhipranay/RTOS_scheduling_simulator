/* Main Dashboard Controller: Step-by-Step Wizard, Task CRUD, Pagination, & Rendering */

(() => {
  const PRESETS = {
    course: [
      { id: 1, execution_time: 2, period: 6, deadline: 5 },
      { id: 2, execution_time: 3, period: 8, deadline: 8 },
      { id: 3, execution_time: 3, period: 12, deadline: 10 },
    ],
    overload: [
      { id: 1, execution_time: 3, period: 6, deadline: 3 },
      { id: 2, execution_time: 2, period: 6, deadline: 4 },
      { id: 3, execution_time: 2, period: 6, deadline: 5 },
      { id: 4, execution_time: 2, period: 12, deadline: 12 },
    ],
    decimal: [
      { id: 1, execution_time: 0.5, period: 1.5, deadline: 1.5 },
      { id: 2, execution_time: 1.0, period: 2.0, deadline: 2.0 },
      { id: 3, execution_time: 0.5, period: 3.0, deadline: 2.5 },
    ],
    edf_vs_rm: [
      { id: 1, execution_time: 2, period: 5, deadline: 5 },
      { id: 2, execution_time: 4, period: 7, deadline: 7 },
    ],
  };

  let tasks = PRESETS.course.map((t) => ({ ...t }));
  let nextTaskId = 4;
  let currentStep = 1;
  let lastSimData = null;
  let needsResim = true;

  // Pagination state for outcomes & MTS decision log
  const paginationState = {
    missedRM: { page: 1, size: 5 },
    missedEDF: { page: 1, size: 5 },
    missedMTS: { page: 1, size: 5 },
    droppedMTS: { page: 1, size: 5 },
    decisionLog: { page: 1, size: 6, filter: "all" },
  };

  function showAppAlert(message, type = "error") {
    const el = document.getElementById("global-alert");
    el.textContent = message;
    el.className = `alert ${type === "error" ? "alert-error" : "alert-info"}`;
    el.classList.remove("hidden");
  }

  function clearAppAlert() {
    const el = document.getElementById("global-alert");
    el.classList.add("hidden");
    el.textContent = "";
  }

  window.showAppAlert = showAppAlert;
  window.clearAppAlert = clearAppAlert;

  function fmt(val) {
    return window.TimelineRenderer.formatNum(val);
  }

  function markTasksChanged() {
    needsResim = true;
    updateStep1Summary();
  }

  function updateStep1Summary() {
    const summaryEl = document.getElementById("step1-summary");
    if (!summaryEl) return;
    if (tasks.length === 0) {
      summaryEl.textContent = "Add at least one task or generate a random task set to continue.";
      return;
    }
    const totalUtil = tasks.reduce((acc, t) => acc + t.execution_time / t.period, 0) * 100;
    summaryEl.textContent = `${tasks.length} task(s) configured | Theoretical utilization: ${totalUtil.toFixed(1)}%`;
  }

  function switchInputMode(mode) {
    document.querySelectorAll(".mode-tab").forEach((btn) => {
      const active = btn.dataset.inputMode === mode;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.getElementById("mode-panel-manual").classList.toggle("hidden", mode !== "manual");
    document.getElementById("mode-panel-random").classList.toggle("hidden", mode !== "random");
  }

  async function goToStep(stepNum) {
    clearAppAlert();
    const target = Number(stepNum);

    // Step 2 and Step 3 require a valid simulated schedule.
    if (target === 2 || target === 3) {
      if (tasks.length === 0) {
        showAppAlert("Add at least one task in Step 1 before simulating.");
        return;
      }
      if (needsResim || !lastSimData) {
        const ok = await runSimulationRequest();
        if (!ok) return;
      }
    }

    currentStep = target;
    document.querySelectorAll(".wizard-step").forEach((el) => {
      el.classList.toggle("hidden", Number(el.dataset.step) !== currentStep);
    });

    document.querySelectorAll(".step-item").forEach((btn) => {
      const s = Number(btn.dataset.stepTarget);
      btn.classList.toggle("is-active", s === currentStep);
      btn.classList.toggle("is-done", s < currentStep && (lastSimData !== null || s === 1));
    });

    // Re-render timeline/charts once their step container is visible for exact layout sizing.
    if (currentStep === 2 && lastSimData) {
      window.TimelineRenderer.render(lastSimData);
    } else if (currentStep === 3 && lastSimData) {
      window.SimCharts.renderSimulationCharts(lastSimData);
    }

    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function renderTaskTable() {
    const tbody = document.getElementById("task-table-body");
    if (tasks.length === 0) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:#64748b;">No tasks configured. Add a task manually or generate a random set.</td></tr>`;
      updateStep1Summary();
      return;
    }
    tbody.innerHTML = tasks
      .map((t) => {
        const util = ((t.execution_time / t.period) * 100).toFixed(1);
        return `
          <tr>
            <td><strong>T${t.id}</strong></td>
            <td class="num">${fmt(t.execution_time)}</td>
            <td class="num">${fmt(t.period)}</td>
            <td class="num">${fmt(t.deadline)}</td>
            <td class="num">${util}%</td>
            <td class="actions-col">
              <div class="table-actions">
                <button type="button" class="btn btn-ghost btn-sm" data-edit="${t.id}">Edit</button>
                <button type="button" class="btn btn-danger-ghost btn-sm" data-delete="${t.id}">Delete</button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
    updateStep1Summary();
  }

  function resetTaskForm() {
    document.getElementById("edit-task-id").value = "";
    document.getElementById("input-exec").value = "";
    document.getElementById("input-period").value = "";
    document.getElementById("input-deadline").value = "";
    document.getElementById("task-form-title").textContent = "Add Task Manually";
    document.getElementById("btn-save-task").textContent = "Add Task";
    document.getElementById("btn-cancel-edit").classList.add("hidden");
  }

  function startEditTask(taskId) {
    const task = tasks.find((t) => t.id === taskId);
    if (!task) return;
    switchInputMode("manual");
    document.getElementById("edit-task-id").value = String(task.id);
    document.getElementById("input-exec").value = String(task.execution_time);
    document.getElementById("input-period").value = String(task.period);
    document.getElementById("input-deadline").value = String(task.deadline);
    document.getElementById("task-form-title").textContent = `Edit Task T${task.id}`;
    document.getElementById("btn-save-task").textContent = "Update Task";
    document.getElementById("btn-cancel-edit").classList.remove("hidden");
  }

  function deleteTask(taskId) {
    tasks = tasks.filter((t) => t.id !== taskId);
    if (document.getElementById("edit-task-id").value === String(taskId)) {
      resetTaskForm();
    }
    markTasksChanged();
    renderTaskTable();
  }

  function handleSaveTask(event) {
    event.preventDefault();
    clearAppAlert();

    const execRaw = document.getElementById("input-exec").value.trim();
    const periodRaw = document.getElementById("input-period").value.trim();
    const deadlineRaw = document.getElementById("input-deadline").value.trim();
    const editIdRaw = document.getElementById("edit-task-id").value.trim();

    const exec = Number(execRaw);
    const period = Number(periodRaw);
    const deadline = deadlineRaw === "" ? period : Number(deadlineRaw);

    if (!execRaw || !Number.isFinite(exec) || exec <= 0) {
      showAppAlert("Execution time must be a positive number.");
      return;
    }
    if (!periodRaw || !Number.isFinite(period) || period <= 0) {
      showAppAlert("Period must be a positive number.");
      return;
    }
    if (!Number.isFinite(deadline) || deadline <= 0) {
      showAppAlert("Deadline must be a positive number.");
      return;
    }

    if (editIdRaw) {
      const editId = Number(editIdRaw);
      const target = tasks.find((t) => t.id === editId);
      if (target) {
        target.execution_time = exec;
        target.period = period;
        target.deadline = deadline;
      }
      resetTaskForm();
    } else {
      const newId = nextTaskId++;
      tasks.push({
        id: newId,
        execution_time: exec,
        period: period,
        deadline: deadline,
      });
      resetTaskForm();
    }
    markTasksChanged();
    renderTaskTable();
  }

  async function handleRandomGenerate(forceNewSeed = false) {
    clearAppAlert();
    const seedInput = document.getElementById("rand-seed");
    const payload = {
      num_tasks: document.getElementById("rand-num-tasks").value,
      min_exec: document.getElementById("rand-min-exec").value,
      max_exec: document.getElementById("rand-max-exec").value,
      min_period: document.getElementById("rand-min-period").value,
      max_period: document.getElementById("rand-max-period").value,
      target_utilization: document.getElementById("rand-util").value,
      deadline_mode: document.getElementById("rand-deadline-mode").value,
      seed: forceNewSeed ? null : (seedInput.value.trim() || null),
      time_precision: document.getElementById("input-precision").value,
    };

    try {
      const resp = await fetch("/api/random-tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.error || "Failed to generate random task set.");
      }
      tasks = data.tasks.map((t) => ({
        id: t.id,
        execution_time: t.execution_time,
        period: t.period,
        deadline: t.deadline,
      }));
      nextTaskId = tasks.reduce((mx, t) => Math.max(mx, t.id), 0) + 1;
      resetTaskForm();
      markTasksChanged();
      renderTaskTable();

      const meta = document.getElementById("random-meta");
      meta.textContent = `Generated ${tasks.length} tasks (seed: ${data.seed}, actual utilization: ${(data.actual_utilization * 100).toFixed(1)}%, H = ${data.hyperperiod}).`;
      if (forceNewSeed) {
        seedInput.value = String(data.seed);
      }
    } catch (err) {
      showAppAlert(err.message);
    }
  }

  function renderQuickSummaryStrip(simData) {
    const strip = document.getElementById("quick-summary-strip");
    if (!strip) return;
    const algos = [
      { key: "RM", cls: "title-rm", showDropped: false },
      { key: "EDF", cls: "title-edf", showDropped: false },
      { key: "MTS", cls: "title-mts", showDropped: true },
    ];
    strip.innerHTML = algos
      .map(({ key, cls, showDropped }) => {
        const s = simData.algorithms[key].statistics;
        const extra = showDropped ? ` | Dropped: ${s.dropped_jobs}` : "";
        return `
          <div class="quick-summary-card">
            <strong class="${cls}">${key}</strong>
            <span class="qs-metrics">Completed: ${s.completed_jobs} | Missed: ${s.missed_jobs}${extra}</span>
          </div>
        `;
      })
      .join("");
  }

  function renderStatsCard(containerId, algoReport, showDropped) {
    const s = algoReport.statistics;
    const container = document.getElementById(containerId);
    const rows = [
      ["Total jobs released", s.total_jobs],
      ["Successfully completed", s.completed_jobs],
      ["Missed-deadline jobs", s.missed_jobs],
      ["Intentionally dropped", showDropped ? s.dropped_jobs : "N/A"],
      ["Pending / incomplete", s.pending_jobs],
      ["CPU utilization", `${s.cpu_utilization}%`],
      ["Idle time", fmt(s.idle_time)],
      ["Total execution time", fmt(s.total_execution_time)],
      ["Preemptions", s.preemptions],
      ["Throughput (jobs/unit)", s.throughput],
    ];
    container.innerHTML = rows
      .map(
        ([k, v]) => `
        <div class="stat-row">
          <span>${k}</span>
          <span class="stat-val">${v}</span>
        </div>
      `
      )
      .join("");
  }

  function buildPaginationHTML(totalItems, page, size, stateKey) {
    if (totalItems <= size) return "";
    const totalPages = Math.max(1, Math.ceil(totalItems / size));
    const start = (page - 1) * size + 1;
    const end = Math.min(totalItems, page * size);
    return `
      <div class="pagination-bar">
        <span>Showing ${start}&ndash;${end} of ${totalItems}</span>
        <div class="pagination-buttons">
          <button type="button" class="btn btn-ghost btn-sm" data-page-key="${stateKey}" data-page-dir="-1" ${page <= 1 ? "disabled" : ""}>&larr; Prev</button>
          <span>Page ${page} / ${totalPages}</span>
          <button type="button" class="btn btn-ghost btn-sm" data-page-key="${stateKey}" data-page-dir="1" ${page >= totalPages ? "disabled" : ""}>Next &rarr;</button>
        </div>
      </div>
    `;
  }

  function renderMissedTable(wrapId, missedList, stateKey) {
    const wrap = document.getElementById(wrapId);
    if (!missedList || missedList.length === 0) {
      wrap.innerHTML = `<div class="empty-state">No missed deadlines.</div>`;
      return;
    }

    const pState = paginationState[stateKey];
    const totalPages = Math.max(1, Math.ceil(missedList.length / pState.size));
    pState.page = Math.min(Math.max(1, pState.page), totalPages);
    const slice = missedList.slice((pState.page - 1) * pState.size, pState.page * pState.size);

    wrap.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>Job ID</th>
            <th class="num">Abs Deadline</th>
            <th class="num">Completion Time</th>
            <th class="num">Remaining at End</th>
          </tr>
        </thead>
        <tbody>
          ${slice
            .map(
              (m) => `
            <tr>
              <td><strong>${m.job_id}</strong></td>
              <td class="num">${fmt(m.absolute_deadline)}</td>
              <td class="num">${m.actual_completion_time !== null ? fmt(m.actual_completion_time) : "Unfinished"}</td>
              <td class="num">${fmt(m.remaining_execution_time)}</td>
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
      ${buildPaginationHTML(missedList.length, pState.page, pState.size, stateKey)}
    `;
  }

  function renderDroppedTable(droppedList) {
    const wrap = document.getElementById("dropped-mts-wrap");
    if (!droppedList || droppedList.length === 0) {
      wrap.innerHTML = `<div class="empty-state">No jobs were intentionally dropped by MTS.</div>`;
      return;
    }

    const pState = paginationState.droppedMTS;
    const totalPages = Math.max(1, Math.ceil(droppedList.length / pState.size));
    pState.page = Math.min(Math.max(1, pState.page), totalPages);
    const slice = droppedList.slice((pState.page - 1) * pState.size, pState.page * pState.size);

    wrap.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>Job ID</th>
            <th class="num">Dropped At</th>
            <th>Reason</th>
          </tr>
        </thead>
        <tbody>
          ${slice
            .map(
              (d) => `
            <tr>
              <td><strong>${d.job_id}</strong></td>
              <td class="num">${fmt(d.dropped_at)}</td>
              <td>${d.reason}</td>
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
      ${buildPaginationHTML(droppedList.length, pState.page, pState.size, "droppedMTS")}
    `;
  }

  function renderDecisionLog(logEntries) {
    const wrap = document.getElementById("mts-decision-log-wrap");
    if (!logEntries || logEntries.length === 0) {
      wrap.innerHTML = `<div class="empty-state">No job drops or preemptions occurred in the MTS schedule.</div>`;
      return;
    }

    const pState = paginationState.decisionLog;
    const filtered =
      pState.filter === "all"
        ? logEntries
        : logEntries.filter((entry) => entry.type === pState.filter);

    if (filtered.length === 0) {
      wrap.innerHTML = `<div class="empty-state">No ${pState.filter} events recorded in this schedule.</div>`;
      return;
    }

    const totalPages = Math.max(1, Math.ceil(filtered.length / pState.size));
    pState.page = Math.min(Math.max(1, pState.page), totalPages);
    const slice = filtered.slice((pState.page - 1) * pState.size, pState.page * pState.size);

    wrap.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th class="num">Time</th>
            <th>Event</th>
            <th>Job</th>
            <th>Explanation</th>
          </tr>
        </thead>
        <tbody>
          ${slice
            .map(
              (entry) => `
            <tr>
              <td class="num">${fmt(entry.time !== undefined ? entry.time : entry.tick)}</td>
              <td><span class="pill-type ${entry.type === "drop" ? "pill-drop" : "pill-preempt"}">${entry.type}</span></td>
              <td><strong>${entry.job_id}</strong></td>
              <td>${entry.reason}</td>
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
      ${buildPaginationHTML(filtered.length, pState.page, pState.size, "decisionLog")}
    `;
  }

  function renderAllOutcomeTables() {
    if (!lastSimData) return;
    renderMissedTable("missed-rm-wrap", lastSimData.algorithms.RM.missed_jobs, "missedRM");
    renderMissedTable("missed-edf-wrap", lastSimData.algorithms.EDF.missed_jobs, "missedEDF");
    renderMissedTable("missed-mts-wrap", lastSimData.algorithms.MTS.missed_jobs, "missedMTS");
    renderDroppedTable(lastSimData.algorithms.MTS.dropped_jobs);
    renderDecisionLog(lastSimData.algorithms.MTS.decision_log);
  }

  function renderComparison(simData) {
    const rm = simData.algorithms.RM.statistics;
    const edf = simData.algorithms.EDF.statistics;
    const mts = simData.algorithms.MTS.statistics;
    const cmp = simData.comparison;

    const pctRm =
      cmp.mts_percentage_improvement.over_rm !== null
        ? `${cmp.mts_percentage_improvement.over_rm >= 0 ? "+" : ""}${cmp.mts_percentage_improvement.over_rm}%`
        : "N/A (RM=0)";
    const pctEdf =
      cmp.mts_percentage_improvement.over_edf !== null
        ? `${cmp.mts_percentage_improvement.over_edf >= 0 ? "+" : ""}${cmp.mts_percentage_improvement.over_edf}%`
        : "N/A (EDF=0)";

    const throughputWinnerText = cmp.is_throughput_tie
      ? `Tie: ${cmp.throughput_winners.join(" & ")} (${cmp.max_throughput})`
      : `${cmp.throughput_winners[0]} (${cmp.max_throughput} jobs/unit)`;

    document.getElementById("winner-callout").innerHTML = `
      <strong>${cmp.winner_headline}</strong>
      <span>${cmp.summary_sentence}</span>
      <div class="winner-meta">
        <span><strong>Highest Throughput:</strong> ${throughputWinnerText}</span>
        <span><strong>MTS vs RM:</strong> ${cmp.completed_differences.mts_vs_rm >= 0 ? "+" : ""}${cmp.completed_differences.mts_vs_rm} jobs (${pctRm})</span>
        <span><strong>MTS vs EDF:</strong> ${cmp.completed_differences.mts_vs_edf >= 0 ? "+" : ""}${cmp.completed_differences.mts_vs_edf} jobs (${pctEdf})</span>
        <span><strong>EDF vs RM:</strong> ${cmp.completed_differences.edf_vs_rm >= 0 ? "+" : ""}${cmp.completed_differences.edf_vs_rm} jobs</span>
      </div>
    `;

    const rows = [
      ["Completed jobs", rm.completed_jobs, edf.completed_jobs, mts.completed_jobs],
      ["Missed jobs", rm.missed_jobs, edf.missed_jobs, mts.missed_jobs],
      ["Dropped jobs", "N/A", "N/A", mts.dropped_jobs],
      ["CPU utilization", `${rm.cpu_utilization}%`, `${edf.cpu_utilization}%`, `${mts.cpu_utilization}%`],
      ["Throughput", rm.throughput, edf.throughput, mts.throughput],
      ["Preemptions", rm.preemptions, edf.preemptions, mts.preemptions],
      ["Idle time", fmt(rm.idle_time), fmt(edf.idle_time), fmt(mts.idle_time)],
    ];

    document.getElementById("comparison-table-body").innerHTML = rows
      .map(
        ([label, v1, v2, v3]) => `
        <tr>
          <td><strong>${label}</strong></td>
          <td class="num">${v1}</td>
          <td class="num">${v2}</td>
          <td class="num">${v3}</td>
        </tr>
      `
      )
      .join("");

    if (currentStep === 3) {
      window.SimCharts.renderSimulationCharts(simData);
    }
  }

  async function runSimulationRequest() {
    clearAppAlert();
    if (tasks.length === 0) {
      showAppAlert("Add at least one task before running a simulation.");
      return false;
    }

    const precision = document.getElementById("input-precision").value;
    try {
      const resp = await fetch("/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tasks, time_precision: precision }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.error || "Simulation failed.");
      }

      lastSimData = data;
      needsResim = false;

      // Reset pagination pages on fresh simulation.
      paginationState.missedRM.page = 1;
      paginationState.missedEDF.page = 1;
      paginationState.missedMTS.page = 1;
      paginationState.droppedMTS.page = 1;
      paginationState.decisionLog.page = 1;

      // Header pills
      document.getElementById("hdr-hyperperiod").textContent = fmt(data.hyperperiod);
      document.getElementById("hdr-jobs").textContent = String(data.total_jobs_released);
      document.getElementById("hdr-util").textContent = `${data.theoretical_utilization}%`;
      const hdrStatus = document.getElementById("hdr-status");
      hdrStatus.textContent = "Simulated";
      hdrStatus.className = "pill-value status-badge status-simulated";

      // MTS solver badge
      const mtsAlgo = data.algorithms.MTS;
      const badge = document.getElementById("mts-mode-badge");
      badge.classList.remove("hidden", "solver-exact", "solver-heuristic");
      if (mtsAlgo.optimization_mode === "exact") {
        badge.textContent = "MTS Mode: Exact Optimal (Branch & Bound)";
        badge.classList.add("solver-exact");
      } else {
        badge.textContent = "MTS Mode: Heuristic (Approximate — Large Search Space)";
        badge.classList.add("solver-heuristic");
      }

      // Timeline, animation, stats, outcomes, comparison
      if (currentStep === 2) {
        window.TimelineRenderer.render(data);
      }
      window.AnimationController.loadSimulation(data);
      renderQuickSummaryStrip(data);

      renderStatsCard("stats-rm", data.algorithms.RM, false);
      renderStatsCard("stats-edf", data.algorithms.EDF, false);
      renderStatsCard("stats-mts", data.algorithms.MTS, true);

      renderAllOutcomeTables();
      renderComparison(data);
      return true;
    } catch (err) {
      const hdrStatus = document.getElementById("hdr-status");
      hdrStatus.textContent = "Error";
      hdrStatus.className = "pill-value status-badge status-error";
      showAppAlert(err.message);
      return false;
    }
  }

  function bindEvents() {
    // Wizard step navigation
    document.querySelectorAll("[data-step-target]").forEach((btn) => {
      btn.addEventListener("click", () => goToStep(btn.dataset.stepTarget));
    });
    document.querySelectorAll("[data-go-step]").forEach((btn) => {
      btn.addEventListener("click", () => goToStep(btn.dataset.goStep));
    });
    document.getElementById("btn-step1-next").addEventListener("click", () => goToStep(2));

    // Step 1 Manual / Random mode tabs
    document.querySelectorAll("[data-input-mode]").forEach((btn) => {
      btn.addEventListener("click", () => switchInputMode(btn.dataset.inputMode));
    });

    document.getElementById("btn-clear-tasks").addEventListener("click", () => {
      tasks = [];
      nextTaskId = 1;
      resetTaskForm();
      markTasksChanged();
      renderTaskTable();
    });

    document.getElementById("input-precision").addEventListener("change", () => {
      markTasksChanged();
    });

    document.getElementById("task-form").addEventListener("submit", handleSaveTask);
    document.getElementById("btn-cancel-edit").addEventListener("click", resetTaskForm);

    document.getElementById("task-table-body").addEventListener("click", (e) => {
      const editBtn = e.target.closest("[data-edit]");
      if (editBtn) {
        startEditTask(Number(editBtn.dataset.edit));
        return;
      }
      const delBtn = e.target.closest("[data-delete]");
      if (delBtn) {
        deleteTask(Number(delBtn.dataset.delete));
      }
    });

    document.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.preset;
        if (!PRESETS[key]) return;
        tasks = PRESETS[key].map((t) => ({ ...t }));
        nextTaskId = tasks.reduce((mx, t) => Math.max(mx, t.id), 0) + 1;
        resetTaskForm();
        markTasksChanged();
        renderTaskTable();
      });
    });

    document.getElementById("random-form").addEventListener("submit", (e) => {
      e.preventDefault();
      handleRandomGenerate(false);
    });
    document.getElementById("btn-regenerate-random").addEventListener("click", () => {
      handleRandomGenerate(true);
    });

    // Pagination delegation for all outcome tables + decision log
    document.getElementById("section-outcomes").addEventListener("click", (e) => {
      const pageBtn = e.target.closest("[data-page-key]");
      if (pageBtn) {
        const key = pageBtn.dataset.pageKey;
        const dir = Number(pageBtn.dataset.pageDir);
        if (paginationState[key]) {
          paginationState[key].page += dir;
          renderAllOutcomeTables();
        }
        return;
      }

      const filterBtn = e.target.closest("[data-log-filter]");
      if (filterBtn) {
        paginationState.decisionLog.filter = filterBtn.dataset.logFilter;
        paginationState.decisionLog.page = 1;
        document.querySelectorAll("[data-log-filter]").forEach((b) => {
          b.classList.toggle("is-active", b === filterBtn);
        });
        if (lastSimData) {
          renderDecisionLog(lastSimData.algorithms.MTS.decision_log);
        }
      }
    });

    document.getElementById("log-page-size").addEventListener("change", (e) => {
      paginationState.decisionLog.size = Number(e.target.value) || 6;
      paginationState.decisionLog.page = 1;
      if (lastSimData) {
        renderDecisionLog(lastSimData.algorithms.MTS.decision_log);
      }
    });

    // Simulation & animation controls
    document.getElementById("btn-run-sim").addEventListener("click", async () => {
      const ok = await runSimulationRequest();
      if (ok && currentStep === 2 && lastSimData) {
        window.TimelineRenderer.render(lastSimData);
      }
    });
    document.getElementById("btn-start-anim").addEventListener("click", () => window.AnimationController.start());
    document.getElementById("btn-pause-anim").addEventListener("click", () => window.AnimationController.pause());
    document.getElementById("btn-resume-anim").addEventListener("click", () => window.AnimationController.resume());
    document.getElementById("btn-reset-anim").addEventListener("click", () => window.AnimationController.reset());
    document.getElementById("anim-speed").addEventListener("change", (e) => {
      window.AnimationController.setSpeed(e.target.value);
    });

    // Timeline zoom controls
    document.getElementById("timeline-zoom").addEventListener("input", (e) => {
      window.TimelineRenderer.setZoom(e.target.value);
    });
    document.getElementById("btn-fit-timeline").addEventListener("click", () => {
      window.TimelineRenderer.fitWidth();
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    renderTaskTable();
    bindEvents();
    window.BenchmarkController.init();
  });
})();
