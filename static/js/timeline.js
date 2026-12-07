/* Timeline Visualization Module for RM, EDF, and MTS */

window.TimelineRenderer = (() => {
  let lastSimData = null;
  let pxPerUnit = 48;

  const els = {
    scroll: () => document.getElementById("timeline-scroll"),
    canvas: () => document.getElementById("timeline-canvas"),
    axis: () => document.getElementById("time-axis"),
    laneRM: () => document.getElementById("lane-rm"),
    laneEDF: () => document.getElementById("lane-edf"),
    laneMTS: () => document.getElementById("lane-mts"),
    tooltip: () => document.getElementById("timeline-tooltip"),
    cursor: () => document.getElementById("time-cursor"),
    cursorHead: () => document.getElementById("cursor-head"),
  };

  function formatNum(n) {
    if (n === null || n === undefined) return "N/A";
    const num = Number(n);
    if (Number.isInteger(num)) return String(num);
    return Number(num.toFixed(4)).toString();
  }

  function formatStatus(status) {
    switch (status) {
      case "completed_on_time":
        return "Completed on time";
      case "missed":
        return "Missed deadline";
      case "dropped":
        return "Intentionally dropped";
      case "pending":
        return "Pending / Incomplete";
      default:
        return status || "Unknown";
    }
  }

  function computeTickStep(hyperperiod, widthPx) {
    const targetTicks = Math.max(4, Math.floor(widthPx / 64));
    const rawStep = hyperperiod / targetTicks;
    if (rawStep <= 0) return 1;
    const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
    const norm = rawStep / mag;
    let nice = 1;
    if (norm <= 1) nice = 1;
    else if (norm <= 2) nice = 2;
    else if (norm <= 5) nice = 5;
    else nice = 10;
    return nice * mag;
  }

  function renderAxisAndGrid(hyperperiod, totalWidth) {
    const axis = els.axis();
    axis.innerHTML = "";
    const step = computeTickStep(hyperperiod, totalWidth);

    const gridPositions = [];
    const count = Math.floor((hyperperiod + 1e-9) / step);
    for (let i = 0; i <= count; i++) {
      const t = Number((i * step).toFixed(6));
      if (t > hyperperiod + 1e-9) break;
      gridPositions.push(t);
    }
    if (
      gridPositions.length === 0 ||
      Math.abs(gridPositions[gridPositions.length - 1] - hyperperiod) > 1e-6
    ) {
      gridPositions.push(hyperperiod);
    }

    for (const t of gridPositions) {
      const x = t * pxPerUnit;
      const tick = document.createElement("div");
      tick.className = "axis-tick";
      tick.style.left = `${x}px`;

      const lbl = document.createElement("span");
      lbl.className = "axis-tick-label";
      lbl.textContent = formatNum(t);
      if (Math.abs(t - hyperperiod) < 1e-6 && x > totalWidth - 36) {
        lbl.style.left = "auto";
        lbl.style.right = "4px";
      }
      tick.appendChild(lbl);
      axis.appendChild(tick);
    }
    return gridPositions;
  }

  function renderMissMarkers(laneEl, missedJobs, totalWidth) {
    if (!missedJobs || missedJobs.length === 0) return;

    // Group misses that occur at the exact same deadline time so labels never collide.
    const byDeadline = new Map();
    for (const m of missedJobs) {
      const key = formatNum(m.absolute_deadline);
      if (!byDeadline.has(key)) {
        byDeadline.set(key, { time: m.absolute_deadline, jobs: [] });
      }
      byDeadline.get(key).jobs.push(m.job_id);
    }

    for (const group of byDeadline.values()) {
      const x = group.time * pxPerUnit;
      const marker = document.createElement("div");
      marker.className = "miss-marker";
      marker.style.left = `${Math.min(totalWidth - 2, x)}px`;

      const pill = document.createElement("span");
      pill.className = "miss-marker-pill";
      pill.textContent = `${group.jobs.join(", ")} MISS`;
      if (x > totalWidth - 95) {
        pill.style.left = "auto";
        pill.style.right = "2px";
      }

      marker.appendChild(pill);
      laneEl.appendChild(marker);
    }
  }

  function renderLane(laneEl, algoKey, algoReport, gridPositions, totalWidth) {
    laneEl.innerHTML = "";
    const segments = algoReport.segments || [];

    for (const t of gridPositions) {
      const gl = document.createElement("div");
      gl.className = "grid-line";
      gl.style.left = `${t * pxPerUnit}px`;
      laneEl.appendChild(gl);
    }

    const jobSegmentCounts = {};
    for (const seg of segments) {
      jobSegmentCounts[seg.job_id] = (jobSegmentCounts[seg.job_id] || 0) + 1;
    }

    for (const seg of segments) {
      const left = seg.start_time * pxPerUnit;
      const width = Math.max(4, (seg.end_time - seg.start_time) * pxPerUnit);
      const isMissed = seg.completion_status === "missed";

      const block = document.createElement("div");
      block.className = `exec-block block-${algoKey.toLowerCase()}`;
      if (jobSegmentCounts[seg.job_id] > 1) {
        block.classList.add("is-split");
      }
      if (isMissed) {
        block.classList.add("is-missed-job");
      }
      if (width < 28) {
        block.classList.add("is-compact");
      }
      block.style.left = `${left}px`;
      block.style.width = `${width}px`;
      block.dataset.jobId = seg.job_id;
      block.dataset.algo = algoKey;
      block.dataset.start = String(seg.start_time);
      block.dataset.end = String(seg.end_time);

      if (isMissed) {
        if (width >= 76) {
          block.textContent = `${seg.job_id} (MISS)`;
        } else if (width >= 40) {
          block.textContent = `${seg.job_id}!`;
        } else if (width >= 22) {
          block.textContent = "MISS";
        } else {
          block.textContent = `T${seg.task_id}!`;
        }
      } else {
        if (width >= 26) {
          block.textContent = seg.job_id;
        } else if (width >= 11) {
          block.textContent = `T${seg.task_id}`;
        } else {
          block.textContent = `${seg.task_id}`;
        }
      }

      block.addEventListener("mouseenter", (e) => {
        highlightJob(algoKey, seg.job_id, true);
        showTooltip(e, algoKey, seg);
      });
      block.addEventListener("mousemove", (e) => positionTooltip(e));
      block.addEventListener("mouseleave", () => {
        highlightJob(algoKey, seg.job_id, false);
        hideTooltip();
      });

      laneEl.appendChild(block);
    }

    // Render explicit deadline-miss labels directly at deadline instants on the lane.
    renderMissMarkers(laneEl, algoReport.missed_jobs, totalWidth);
  }

  function highlightJob(algoKey, jobId, active) {
    const lane =
      algoKey === "RM" ? els.laneRM() : algoKey === "EDF" ? els.laneEDF() : els.laneMTS();
    const matches = lane.querySelectorAll(`.exec-block[data-job-id="${CSS.escape(jobId)}"]`);
    matches.forEach((el) => el.classList.toggle("is-highlighted", active));
  }

  function showTooltip(event, algoKey, seg) {
    const tt = els.tooltip();
    const completionLine =
      seg.completion_time !== null && seg.completion_time !== undefined
        ? `${formatStatus(seg.completion_status)} (t=${formatNum(seg.completion_time)})`
        : formatStatus(seg.completion_status);

    tt.innerHTML = `
      <div class="tt-title">${algoKey} &bull; ${seg.job_id}</div>
      <div class="tt-row"><span class="tt-k">Job ID</span><span class="tt-v">${seg.job_id}</span></div>
      <div class="tt-row"><span class="tt-k">Task ID</span><span class="tt-v">${seg.task_name}</span></div>
      <div class="tt-row"><span class="tt-k">Arrival Time</span><span class="tt-v">${formatNum(seg.arrival_time)}</span></div>
      <div class="tt-row"><span class="tt-k">Absolute Deadline</span><span class="tt-v">${formatNum(seg.absolute_deadline)}</span></div>
      <div class="tt-row"><span class="tt-k">Execution Time</span><span class="tt-v">${formatNum(seg.execution_time)}</span></div>
      <div class="tt-row"><span class="tt-k">Remaining Exec</span><span class="tt-v">${formatNum(seg.remaining_time)}</span></div>
      <div class="tt-row"><span class="tt-k">Segment Window</span><span class="tt-v">[${formatNum(seg.start_time)}, ${formatNum(seg.end_time)}]</span></div>
      <div class="tt-row"><span class="tt-k">Status</span><span class="tt-v">${completionLine}</span></div>
    `;
    tt.classList.remove("hidden");
    positionTooltip(event);
  }

  function positionTooltip(event) {
    const tt = els.tooltip();
    const offset = 14;
    const rect = tt.getBoundingClientRect();
    let x = event.clientX + offset;
    let y = event.clientY + offset;
    if (x + rect.width > window.innerWidth - 10) {
      x = event.clientX - rect.width - offset;
    }
    if (y + rect.height > window.innerHeight - 10) {
      y = event.clientY - rect.height - offset;
    }
    tt.style.left = `${Math.max(8, x)}px`;
    tt.style.top = `${Math.max(8, y)}px`;
  }

  function hideTooltip() {
    els.tooltip().classList.add("hidden");
  }

  function render(simData) {
    lastSimData = simData;
    const hyperperiod = simData.hyperperiod;
    const scrollBox = els.scroll();
    const minVisibleWidth = Math.max(600, scrollBox.clientWidth - 2);
    const desiredWidth = Math.max(minVisibleWidth, Math.ceil(hyperperiod * pxPerUnit));

    const canvas = els.canvas();
    canvas.style.width = `${desiredWidth}px`;

    const effectiveScale = desiredWidth / hyperperiod;
    const prevScale = pxPerUnit;
    pxPerUnit = effectiveScale;

    const gridPositions = renderAxisAndGrid(hyperperiod, desiredWidth);
    renderLane(els.laneRM(), "RM", simData.algorithms.RM, gridPositions, desiredWidth);
    renderLane(els.laneEDF(), "EDF", simData.algorithms.EDF, gridPositions, desiredWidth);
    renderLane(els.laneMTS(), "MTS", simData.algorithms.MTS, gridPositions, desiredWidth);

    pxPerUnit = prevScale;
    setCursor(null);
  }

  function fitWidth() {
    if (!lastSimData) return;
    const scrollBox = els.scroll();
    const avail = Math.max(400, scrollBox.clientWidth - 16);
    const targetPx = Math.max(4, Math.min(140, avail / lastSimData.hyperperiod));
    pxPerUnit = targetPx;
    const slider = document.getElementById("timeline-zoom");
    if (slider) slider.value = String(Math.round(Math.max(16, Math.min(140, targetPx))));
    render(lastSimData);
  }

  function setZoom(newPxPerUnit) {
    pxPerUnit = Number(newPxPerUnit) || 48;
    if (lastSimData) {
      render(lastSimData);
    }
  }

  function setCursor(currentTime) {
    const cursor = els.cursor();
    const head = els.cursorHead();
    const blocks = document.querySelectorAll(".exec-block");

    if (currentTime === null || !lastSimData) {
      cursor.classList.add("hidden");
      blocks.forEach((b) => b.classList.remove("is-future"));
      return;
    }

    const hyperperiod = lastSimData.hyperperiod;
    const scrollBox = els.scroll();
    const canvasWidth = els.canvas().clientWidth || scrollBox.clientWidth;
    const scale = canvasWidth / hyperperiod;
    const x = Math.min(canvasWidth, Math.max(0, currentTime * scale));

    cursor.classList.remove("hidden");
    cursor.style.left = `${x}px`;
    head.textContent = formatNum(Number(currentTime.toFixed(2)));

    blocks.forEach((b) => {
      const start = Number(b.dataset.start);
      b.classList.toggle("is-future", start > currentTime + 1e-9);
    });

    if (x > scrollBox.scrollLeft + scrollBox.clientWidth - 60) {
      scrollBox.scrollLeft = Math.max(0, x - scrollBox.clientWidth * 0.7);
    } else if (x < scrollBox.scrollLeft) {
      scrollBox.scrollLeft = Math.max(0, x - 40);
    }
  }

  function clear() {
    lastSimData = null;
    els.axis().innerHTML = "";
    els.laneRM().innerHTML = "";
    els.laneEDF().innerHTML = "";
    els.laneMTS().innerHTML = "";
    setCursor(null);
  }

  return {
    render,
    fitWidth,
    setZoom,
    setCursor,
    clear,
    formatNum,
    formatStatus,
  };
})();
