# RTOS Scheduling Simulator & Comparative Analyzer

An interactive web-based simulator and comparative analyzer for single-CPU periodic real-time scheduling algorithms:

- **Rate Monotonic (RM)** — Preemptive fixed-priority scheduling based on shortest period.
- **Earliest Deadline First (EDF)** — Preemptive dynamic-priority scheduling based on earliest absolute deadline.
- **Maximum Throughput Scheduling (MTS)** — Custom preemptive scheduling algorithm maximizing the number of jobs completed before their deadlines, using exact branch-and-bound optimization (with independent-interval decomposition) for small task sets and polynomial heuristic fallback for larger overloaded sets.

## Architecture Breakdown

- **Core Scheduling Engine ([`scheduler.py`](scheduler.py))**:
  - Periodic task validation, tick normalization, and LCM hyperperiod job generation (`normalize_tasks`, `generate_jobs`)
  - Unified policy job extractor (`pick_next_job`)
  - Core scheduling algorithms: `schedule_rm`, `schedule_edf`, `schedule_mts`
- **Supporting Analytics, Summary, Benchmarking & UI**:
  - [`analyzer.py`](analyzer.py): Per-algorithm metrics, comparative summary, simulation runner, random task generator, and multithreaded benchmarking
  - [`app.py`](app.py), [`templates/index.html`](templates/index.html), [`static/`](static/): Flask API and interactive multi-step dashboard, timeline visualization, animation, and charts

## Project Structure

```
RTOS_scheduler/
├── app.py
├── scheduler.py
├── analyzer.py
├── requirements.txt
├── templates/
│   └── index.html
├── static/
│   ├── css/style.css
│   ├── vendor/chart.umd.min.js
│   └── js/
│       ├── main.js
│       ├── timeline.js
│       ├── animation.js
│       ├── charts.js
│       └── benchmark.js
└── tests/
    ├── test_api.py
    ├── test_rm.py
    ├── test_edf.py
    ├── test_mts.py
    ├── test_simulation.py
    └── test_benchmark.py
```

## Installation

```bash
pip install -r requirements.txt
```

## Running the Application

```bash
python3 app.py
```

Then open http://127.0.0.1:5000 in your browser.

## Running the Unit Tests

```bash
python3 -m pytest tests/ -v
```
