/* Synchronized Animation Controller driven strictly by backend schedules */

window.AnimationController = (() => {
  let simData = null;
  let state = "idle"; // idle | running | paused | completed
  let currentTime = 0;
  let speed = 1;
  let rafId = null;
  let lastFrameTs = null;

  function findActiveJob(segments, t) {
    for (const seg of segments) {
      if (t >= seg.start_time - 1e-9 && t < seg.end_time - 1e-9) {
        return seg.job_id;
      }
    }
    return "IDLE";
  }

  function updateUI() {
    const timeEl = document.getElementById("anim-time-display");
    const rmEl = document.getElementById("live-rm");
    const edfEl = document.getElementById("live-edf");
    const mtsEl = document.getElementById("live-mts");

    if (!simData) {
      timeEl.textContent = "0 / 0";
      rmEl.textContent = "IDLE";
      edfEl.textContent = "IDLE";
      mtsEl.textContent = "IDLE";
      updateButtons();
      return;
    }

    const h = simData.hyperperiod;
    const tStr = window.TimelineRenderer.formatNum(Number(currentTime.toFixed(2)));
    const hStr = window.TimelineRenderer.formatNum(h);
    timeEl.textContent = `${tStr} / ${hStr}`;

    if (state === "idle") {
      rmEl.textContent = "IDLE";
      edfEl.textContent = "IDLE";
      mtsEl.textContent = "IDLE";
      window.TimelineRenderer.setCursor(null);
    } else if (currentTime >= h - 1e-9) {
      rmEl.textContent = "DONE";
      edfEl.textContent = "DONE";
      mtsEl.textContent = "DONE";
      window.TimelineRenderer.setCursor(h);
    } else {
      rmEl.textContent = findActiveJob(simData.algorithms.RM.segments, currentTime);
      edfEl.textContent = findActiveJob(simData.algorithms.EDF.segments, currentTime);
      mtsEl.textContent = findActiveJob(simData.algorithms.MTS.segments, currentTime);
      window.TimelineRenderer.setCursor(currentTime);
    }

    updateButtons();
  }

  function updateButtons() {
    const btnStart = document.getElementById("btn-start-anim");
    const btnPause = document.getElementById("btn-pause-anim");
    const btnResume = document.getElementById("btn-resume-anim");
    const btnReset = document.getElementById("btn-reset-anim");

    const hasSim = simData !== null;
    btnStart.disabled = !hasSim || state === "running";
    btnPause.disabled = state !== "running";
    btnResume.disabled = state !== "paused";
    btnReset.disabled = !hasSim || (state === "idle" && currentTime === 0);

    const hdrStatus = document.getElementById("hdr-status");
    if (!hasSim) return;
    if (state === "running") {
      hdrStatus.textContent = "Animating";
      hdrStatus.className = "pill-value status-badge status-animating";
    } else if (state === "paused") {
      hdrStatus.textContent = "Paused";
      hdrStatus.className = "pill-value status-badge status-paused";
    } else if (state === "completed") {
      hdrStatus.textContent = "Completed";
      hdrStatus.className = "pill-value status-badge status-simulated";
    } else {
      hdrStatus.textContent = "Simulated";
      hdrStatus.className = "pill-value status-badge status-simulated";
    }
  }

  function stepFrame(timestamp) {
    if (state !== "running" || !simData) return;
    if (lastFrameTs === null) {
      lastFrameTs = timestamp;
    }
    const elapsedSec = (timestamp - lastFrameTs) / 1000;
    lastFrameTs = timestamp;

    // Base animation rate: scales smoothly with hyperperiod so typical runs take ~6-12s at 1x.
    const baseUnitsPerSec = Math.max(1.5, simData.hyperperiod / 10);
    currentTime += elapsedSec * baseUnitsPerSec * speed;

    if (currentTime >= simData.hyperperiod) {
      currentTime = simData.hyperperiod;
      state = "completed";
      rafId = null;
      updateUI();
      return;
    }

    updateUI();
    rafId = window.requestAnimationFrame(stepFrame);
  }

  function loadSimulation(data) {
    stopLoop();
    simData = data;
    state = "idle";
    currentTime = 0;
    updateUI();
  }

  function start() {
    if (!simData) return;
    stopLoop();
    currentTime = 0;
    state = "running";
    lastFrameTs = null;
    updateUI();
    rafId = window.requestAnimationFrame(stepFrame);
  }

  function pause() {
    if (state !== "running") return;
    stopLoop();
    state = "paused";
    updateUI();
  }

  function resume() {
    if (state !== "paused" || !simData) return;
    state = "running";
    lastFrameTs = null;
    updateUI();
    rafId = window.requestAnimationFrame(stepFrame);
  }

  function reset() {
    stopLoop();
    state = "idle";
    currentTime = 0;
    updateUI();
  }

  function setSpeed(val) {
    speed = Number(val) || 1;
  }

  function stopLoop() {
    if (rafId !== null) {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
    lastFrameTs = null;
  }

  return {
    loadSimulation,
    start,
    pause,
    resume,
    reset,
    setSpeed,
  };
})();
