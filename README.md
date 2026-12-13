# MarginRadar — Unified Cloud FinOps & Customer Retention Command Center

**MarginRadar** unifies **CloudLeak** (cloud infrastructure cost anomaly detection) and **ChurnRadar** (enterprise tenant usage, latency, and error-rate retention telemetry) into one operational command center.

---

## Core Engineering Principle: Deterministic Math vs. Grounded AI

MarginRadar strictly separates statistical anomaly math from generative synthesis:

1. **Deterministic Anomaly & Root-Cause Engine (`backend/app/detector.py`)**
   - Uses **72-hour lagged rolling baselines** (`shift(1).rolling(72, min_periods=24)`) in Pandas/NumPy so active spikes never contaminate their own baseline.
   - Flags **CloudLeak** cost anomalies (`z_score >= 2.8` and excess spend `>= $15/hr`) and computes exact dollar exposure:
     $$\text{Projected 30-Day Burn} = (\text{Current Hourly Cost} - \text{Baseline Hourly Cost}) \times 24 \times 30$$
   - Flags **ChurnRadar** enterprise tenant regressions (error-rate spikes `z >= 2.8`, p95 latency spikes `z >= 3.0`, or API/seat adoption drops `z <= -2.5`) and computes bounded **ARR at Risk** weighted by anomaly severity.
   - Correlates anomalies temporally against Git deployments (`[-30m, +240m]`) and SQL/API slow-query logs (`[-90m, +60m]`), merging shared root-cause signals into **`dual_impact`** incidents.

2. **Grounded AI Action Layer (`backend/app/synthesizer.py`)**
   - Generates verified SQL/Terraform/code remediation diffs and Customer Success (CSM) outreach drafts strictly grounded in the detected commit SHA, file paths, query fingerprints, tenant names, and dollar figures.
   - Works **100% out-of-the-box** via a deterministic template fallback (`synthesis_mode: "deterministic_fallback"`), and automatically upgrades to live LLM synthesis (`synthesis_mode: "llm"`) when `OPENAI_API_KEY` or `GEMINI_API_KEY` is configured.

---

## Architecture

```mermaid
flowchart LR
    SIM["14-Day Telemetry Simulator<br/>(Cloud, Tenant, Git, SQL/API Logs)"] --> DB[("SQLite<br/>margin_radar.db")]
    DB --> DET["Deterministic Detector<br/>72h Lagged Z-Score +<br/>Temporal Root-Cause Correlator"]
    DET -->|"Exact Dollar Exposure<br/>(30d Burn + ARR at Risk)"| SYN["Grounded Synthesizer<br/>(LLM API or Offline Fallback)"]
    SYN --> API["FastAPI REST API<br/>(/api/dashboard, /api/simulate, /api/incidents/:id/action)"]
    API --> UI["Next.js Command Center<br/>KpiHeader · TelemetryChart · IncidentCard · ScenarioModal"]
```

---

## Repository Structure

```text
margin-radar/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI server + CORS + startup auto-seeding
│   │   ├── database.py          # SQLite schema & connection helpers
│   │   ├── simulator.py         # 14-day hourly SaaS telemetry generator + live incident injector
│   │   ├── detector.py          # Rolling 72h z-score engine + Git/SQL root-cause correlator
│   │   ├── synthesizer.py       # Grounded SQL/Terraform fix + CSM outreach generator
│   │   └── schemas.py           # Strict Pydantic v2 models
│   ├── requirements.txt
│   └── tests/
│       └── test_detector.py     # Unit & API lifecycle tests
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   │   ├── page.tsx         # Main MarginRadar Command Center UI
│   │   │   └── layout.tsx       # Dark-mode observability theme
│   │   ├── components/
│   │   │   ├── KpiHeader.tsx    # Daily Cloud Burn, ARR at Risk, Active Incidents, Margin Protected
│   │   │   ├── TelemetryChart.tsx # Dual-axis cloud spend vs. tenant health Recharts graph
│   │   │   ├── IncidentCard.tsx # Ranked incident feed with evidence lineage, fix diff & CSM draft
│   │   │   └── ScenarioModal.tsx # Interactive "Inject Live Incident" playground
│   │   └── lib/api.ts           # Typed API client
│   └── package.json
└── README.md
```

---

## Quick Start

### 1. Backend (FastAPI + SQLite)

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

> **Optional LLM Synthesis:** Set `OPENAI_API_KEY` (or `GEMINI_API_KEY`) in your environment before starting `uvicorn` to enable live LLM synthesis. Without an API key, MarginRadar runs fully offline using its grounded deterministic fallback.

### 2. Frontend (Next.js App Router)

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser. The backend automatically seeds 14 days (336 hours) of multi-service cloud telemetry, 5 enterprise tenant accounts, Git deployments, and SQL/API logs on first boot.

### 3. Run Real External Sources (`LIVE_REAL` Mode)

MarginRadar can run against real live data sources alongside (or instead of) the demo sandbox:

1. **Real Target SaaS Microservice (Port `8001`) + Concurrent Load Runner:**
   ```powershell
   # Terminal A (MarginRadar backend on :8000)
   cd backend
   .\.venv\Scripts\uvicorn app.main:app --reload --port 8000

   # Terminal B (MarginRadar frontend on :3000)
   cd frontend
   npm run dev

   # Terminal C (Instrumented SaaS target microservice on :8001)
   cd margin-radar
   backend\.venv\Scripts\uvicorn scripts.real_target_service:app --port 8001

   # Terminal D (Send real concurrent HTTP/SQL traffic — normal or degraded)
   backend\.venv\Scripts\python scripts\run_real_traffic.py --mode normal --rounds 5
   backend\.venv\Scripts\python scripts\run_real_traffic.py --mode degrade --rounds 6
   ```
2. **Real PostgreSQL `pg_stat_statements` Poller (10s) & GitHub 30s Poller:**
   - Open [http://localhost:3000/integrations](http://localhost:3000/integrations), connect any PostgreSQL/Neon/Supabase DSN or public GitHub `owner/repo`, and switch the top header mode toggle to **`LIVE_REAL`**.

### 4. Deploy All-in-One on Vercel (Single Project — No Render Needed)

MarginRadar uses [vercel.json](vercel.json) (Vercel Services) so a single Vercel project builds and serves **both** the Next.js UI (`frontend/`) and FastAPI Python backend (`backend/main.py` at `/api/*`) on the same `.vercel.app` URL:

1. Go to [vercel.com/new](https://vercel.com/new) and import `Kusuma-Ramesh/margin-radar`.
2. Keep **Root Directory** as `.` (repository root) and click **Deploy**.
3. Optional environment variables in Vercel Project Settings: `GITHUB_TOKEN`, `GITHUB_WEBHOOK_SECRET`, `GEMINI_API_KEY`, or `DEFAULT_GITHUB_REPO` (defaults to `Kusuma-Ramesh/margin-radar` in `LIVE_REAL` mode).

> **Optional Local 1-Command Launcher:** Run `.\start.ps1` on Windows to start both backend (`:8000`) and frontend (`:3000`) and open the dashboard automatically. Separate Render deployment also remains supported via [render.yaml](render.yaml).

### 5. Run Backend Tests

```bash
cd backend
.\.venv\Scripts\python -m pytest tests/test_detector.py -v
```

---

## Observed Benchmark & Verification Metrics

Measured on local Python 3.14 + SQLite + Pandas/NumPy (`backend/tests/test_detector.py` and pipeline timing):

| Metric | Observed Result |
| --- | --- |
| **14-Day Telemetry Seeding (336h × 4 services × 5 tenants)** | `125.2 ms` |
| **Full Detection + Correlation + Synthesis Pass** | `122.8 ms` |
| **Clean Baseline False-Positive Rate (336h nominal)** | `0` false positives (`test_clean_baseline_produces_zero_false_positives`) |
| **Seeded Dual-Impact Exposure (`aws-rds-prod` + `Acme Corp`)** | `$122,281.13` 30d burn + `$384,000.00` ARR at risk (`0.98` confidence) |
| **Unit & API Lifecycle Suite (`pytest`)** | `7 / 7` passing in `28.38s` (includes 20-scenario benchmark `P=1.0, R=1.0, F1=1.0, Attr=1.0`) |
| **Frontend Production Build (`next build`)** | Compiled cleanly across `/`, `/stream`, `/ingest`, `/benchmark` (`207 kB` First Load JS on `/`) |

---

## License & Attribution

Licensed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE) for attribution details.

