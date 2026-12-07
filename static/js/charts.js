/* Chart.js Rendering Module for Simulation & Benchmark Analytics */

window.SimCharts = (() => {
  const instances = {};

  const COLORS = {
    RM: { bg: "rgba(220, 38, 38, 0.82)", border: "#991b1b" },
    EDF: { bg: "rgba(37, 99, 235, 0.82)", border: "#1e40af" },
    MTS: { bg: "rgba(22, 163, 74, 0.82)", border: "#166534" },
    TIE: { bg: "rgba(100, 116, 139, 0.82)", border: "#475569" },
  };

  function upsertChart(canvasId, config) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof window.Chart === "undefined") return;
    if (instances[canvasId]) {
      instances[canvasId].destroy();
    }
    instances[canvasId] = new window.Chart(canvas.getContext("2d"), config);
  }

  function renderSimulationCharts(simData) {
    const rm = simData.algorithms.RM.statistics;
    const edf = simData.algorithms.EDF.statistics;
    const mts = simData.algorithms.MTS.statistics;

    upsertChart("chart-sim-outcomes", {
      type: "bar",
      data: {
        labels: ["RM", "EDF", "MTS"],
        datasets: [
          {
            label: "Completed On Time",
            data: [rm.completed_jobs, edf.completed_jobs, mts.completed_jobs],
            backgroundColor: "rgba(22, 163, 74, 0.82)",
            borderRadius: 4,
          },
          {
            label: "Missed Deadline",
            data: [rm.missed_jobs, edf.missed_jobs, mts.missed_jobs],
            backgroundColor: "rgba(220, 38, 38, 0.82)",
            borderRadius: 4,
          },
          {
            label: "Intentionally Dropped",
            data: [0, 0, mts.dropped_jobs_count],
            backgroundColor: "rgba(245, 158, 11, 0.85)",
            borderRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
        scales: {
          y: { beginAtZero: true, ticks: { precision: 0 } },
        },
      },
    });

    upsertChart("chart-sim-perf", {
      type: "bar",
      data: {
        labels: ["RM", "EDF", "MTS"],
        datasets: [
          {
            label: "CPU Utilization (%)",
            data: [rm.cpu_utilization, edf.cpu_utilization, mts.cpu_utilization],
            backgroundColor: "rgba(37, 99, 235, 0.78)",
            yAxisID: "y",
            borderRadius: 4,
          },
          {
            label: "Throughput (jobs/unit)",
            data: [rm.throughput, edf.throughput, mts.throughput],
            backgroundColor: "rgba(15, 118, 110, 0.82)",
            yAxisID: "y1",
            borderRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
        scales: {
          y: {
            type: "linear",
            position: "left",
            beginAtZero: true,
            max: 100,
            title: { display: true, text: "CPU Utilization (%)" },
          },
          y1: {
            type: "linear",
            position: "right",
            beginAtZero: true,
            grid: { drawOnChartArea: false },
            title: { display: true, text: "Throughput" },
          },
        },
      },
    });
  }

  function renderBenchmarkCharts(bench) {
    const avg = bench.averages;

    upsertChart("chart-bench-completed", {
      type: "bar",
      data: {
        labels: ["RM", "EDF", "MTS"],
        datasets: [
          {
            label: "Avg Completed Jobs",
            data: [
              avg.RM.avg_completed_jobs,
              avg.EDF.avg_completed_jobs,
              avg.MTS.avg_completed_jobs,
            ],
            backgroundColor: [COLORS.RM.bg, COLORS.EDF.bg, COLORS.MTS.bg],
            borderColor: [COLORS.RM.border, COLORS.EDF.border, COLORS.MTS.border],
            borderWidth: 1,
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true } },
      },
    });

    upsertChart("chart-bench-throughput", {
      type: "bar",
      data: {
        labels: ["RM", "EDF", "MTS"],
        datasets: [
          {
            label: "Avg Throughput",
            data: [
              avg.RM.avg_throughput,
              avg.EDF.avg_throughput,
              avg.MTS.avg_throughput,
            ],
            backgroundColor: [COLORS.RM.bg, COLORS.EDF.bg, COLORS.MTS.bg],
            borderColor: [COLORS.RM.border, COLORS.EDF.border, COLORS.MTS.border],
            borderWidth: 1,
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true } },
      },
    });

    upsertChart("chart-bench-missed", {
      type: "bar",
      data: {
        labels: ["RM", "EDF", "MTS"],
        datasets: [
          {
            label: "Avg Missed Jobs",
            data: [
              avg.RM.avg_missed_jobs,
              avg.EDF.avg_missed_jobs,
              avg.MTS.avg_missed_jobs,
            ],
            backgroundColor: [COLORS.RM.bg, COLORS.EDF.bg, COLORS.MTS.bg],
            borderColor: [COLORS.RM.border, COLORS.EDF.border, COLORS.MTS.border],
            borderWidth: 1,
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true } },
      },
    });

    upsertChart("chart-bench-wins", {
      type: "doughnut",
      data: {
        labels: ["RM Wins", "EDF Wins", "MTS Wins", "Ties"],
        datasets: [
          {
            data: [
              bench.wins.RM,
              bench.wins.EDF,
              bench.wins.MTS,
              bench.ties,
            ],
            backgroundColor: [
              COLORS.RM.bg,
              COLORS.EDF.bg,
              COLORS.MTS.bg,
              COLORS.TIE.bg,
            ],
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
      },
    });

    const series = bench.utilization_series || [];
    upsertChart("chart-bench-util", {
      type: "line",
      data: {
        labels: series.map((pt) => `${pt.utilization}`),
        datasets: [
          {
            label: "RM Avg Completed",
            data: series.map((pt) => pt.rm_avg_completed),
            borderColor: COLORS.RM.border,
            backgroundColor: COLORS.RM.bg,
            tension: 0.25,
          },
          {
            label: "EDF Avg Completed",
            data: series.map((pt) => pt.edf_avg_completed),
            borderColor: COLORS.EDF.border,
            backgroundColor: COLORS.EDF.bg,
            tension: 0.25,
          },
          {
            label: "MTS Avg Completed",
            data: series.map((pt) => pt.mts_avg_completed),
            borderColor: COLORS.MTS.border,
            backgroundColor: COLORS.MTS.bg,
            tension: 0.25,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
        scales: {
          x: { title: { display: true, text: "Target / Actual Utilization" } },
          y: { beginAtZero: true, title: { display: true, text: "Avg Completed Jobs" } },
        },
      },
    });
  }

  return {
    renderSimulationCharts,
    renderBenchmarkCharts,
  };
})();
