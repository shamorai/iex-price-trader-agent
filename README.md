# ⚡ IEX Price Trader Agent

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![Reflex](https://img.shields.io/badge/Frontend-Reflex-purple)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)
![Vercel](https://img.shields.io/badge/Hosted%20on-Vercel-black?logo=vercel)
![Render](https://img.shields.io/badge/Hosted%20on-Render-46E3B7?logo=render&logoColor=black)

An interactive full-stack trading terminal and AI agent console for monitoring and analyzing Indian Energy Exchange (IEX) prices in real time. Built with a decoupled **Reflex** pure-Python UI, a **FastAPI** backend service, and deployed seamlessly across **Vercel** and **Render**.

---

## 🌐 Live Deployments

| Component | Platform | URL |
| :--- | :--- | :--- |
| **Frontend Terminal** | Vercel | https://iex-trader-terminal.vercel.app |
| **Reflex Backend (WebSocket)** | Render | https://iex-price-trader-agent-1.onrender.com |
| **FastAPI Backend (Docs)** | Render | https://iex-price-trader-agent.onrender.com/docs |
| **Health Check Endpoint** | Render | https://iex-price-trader-agent-1.onrender.com/ping |

> **Note:** The Reflex backend is kept awake via **UptimeRobot** pinging `/ping`. Because Render's free tier spins down inactive services after 15 minutes, the FastAPI backend may take 30–60 seconds to wake up on the first request after idle periods.

---

## 🏗️ Architecture

```mermaid
flowchart LR
    U[User Browser] --> V[Vercel Static Frontend<br/>iex-trader-terminal.vercel.app]
    V -- WebSocket wss:///_event --> R[Render: Reflex Backend<br/>iex-price-trader-agent-1]
    V -- REST API --> F[Render: FastAPI Backend<br/>iex-price-trader-agent]
    M[UptimeRobot] -- HTTP /ping --> R
```

---

## ✨ Key Features

- **Real-Time Terminal UI:** Dark-themed Radix UI trading console built in pure Python with Reflex.
- **Live WebSocket Updates:** Seamless bi-directional communication between the Vercel-hosted static client and the Render-hosted Reflex backend.
- **Decoupled Backend API:** FastAPI service exposing interactive Swagger documentation (`/docs`) and REST endpoints.
- **Uptime Monitoring:** Automated HTTP(s) health check monitoring on `/ping` via UptimeRobot to prevent cold starts on the primary backend.
- **CORS-Hardened Handshakes:** Production WebSocket origins strictly scoped to the Vercel production domain and local dev server.

---

## 🛠️ Tech Stack

- **Frontend:** Reflex (React static export), Radix Themes
- **Backend:** Python, FastAPI, Reflex ASGI Server
- **Deployment:** Vercel (Frontend), Render (Backends)
- **Monitoring:** UptimeRobot
- **Package Management:** `uv` / `pip`

---

## 📁 Project Structure

```text
iex-price-trader-agent/
├── artifacts/
│   ├── iex_quantile_model.*     # Trained quantile forecasting model artifact
│   └── metrics.json             # Model evaluation metrics
├── data/
│   ├── iex_dam_features.*       # Engineered feature dataset
│   └── iex_dam_raw.parquet      # Raw IEX DAM market data
├── src/
│   ├── agent/
│   │   ├── graph.py             # LangGraph agent workflow
│   │   ├── state.py             # Agent state definitions
│   │   └── tools.py             # Agent tools & integrations
│   ├── api/
│   │   ├── main.py              # FastAPI application entrypoint
│   │   └── schemas.py           # Pydantic request/response schemas
│   ├── data/
│   │   ├── features.py          # Feature engineering pipeline
│   │   └── ingest.py            # Data ingestion pipeline
│   ├── forecasting/
│   │   ├── evaluate.py          # Model evaluation logic
│   │   ├── registry.py          # Model registry management
│   │   └── train.py             # Model training pipeline
│   └── config.py                # Centralized app configuration
├── tests/
│   ├── test_api.py              # API endpoint tests
│   └── test_features.py         # Feature pipeline tests
├── ui/
│   ├── assets/                  # Static UI assets
│   ├── iex_console/
│   │   ├── __init__.py
│   │   └── iex_console.py       # Pure-Python Reflex terminal UI & state
│   ├── reflex.lock/
│   │   ├── bun.lock
│   │   └── package.json
│   ├── .gitignore
│   ├── AGENTS.md
│   ├── CLAUDE.md
│   ├── requirements.txt         # UI-specific Python dependencies
│   ├── rxconfig.py              # Reflex API URL & CORS configuration
│   └── vercel.json              # Vercel deployment settings
├── .dockerignore
├── .env                         # Environment variables (ignored in Git)
├── .gitignore
├── docker-compose.yml           # Multi-service container orchestration
├── Dockerfile                   # Backend container definition
└── requirements.txt             # Root Python dependencies
```

---

## 💻 Local Development Setup

### 1. Clone the repository

```bash
git clone [https://github.com/shamorai/iex-price-trader-agent.git](https://github.com/shamorai/iex-price-trader-agent.git)
cd iex-price-trader-agent
```

### 2. Install dependencies

Using `uv` (recommended) or `pip`:

```bash
uv venv
uv pip install -r requirements.txt
```

### 3. Run the Reflex UI locally

```bash
cd ui
reflex run
```

The local console will be available at `http://localhost:3000`.

---

## 🚀 Production Deployment (Vercel + Render)

### 1. Configure `ui/rxconfig.py`

Ensure `api_url` points to your production Reflex backend and `cors_allowed_origins` allows your Vercel origin (without a trailing slash):

```python
import reflex as rx

config = rx.Config(
    app_name="iex_console",
    api_url="[https://iex-price-trader-agent-1.onrender.com](https://iex-price-trader-agent-1.onrender.com)",
    cors_allowed_origins=[
        "[https://iex-trader-terminal.vercel.app](https://iex-trader-terminal.vercel.app)",
        "http://localhost:3000",
    ],
    plugins=[
        rx.plugins.RadixThemesPlugin(
            theme=rx.theme(appearance="dark", accent_color="cyan")
        )
    ],
    disable_plugins=[rx.plugins.sitemap.SitemapPlugin],
)
```

### 2. Export and deploy the static frontend to Vercel

```bash
reflex export --frontend-only --no-zip
npx vercel --prod .web/build/client
```

### 3. Render Backend Start Command

```bash
reflex run --backend-only --env prod --backend-port $PORT --backend-host 0.0.0.0
```

---

## 🩺 Health Check & Monitoring

- **Health Endpoint:** `GET https://iex-price-trader-agent-1.onrender.com/ping` → returns `"pong"`
- **UptimeRobot Setup:** HTTP(s) monitor targeting `/ping` every 5–10 minutes to keep the Reflex backend within Render's free-tier monthly instance hours (750 hrs/month).

---

## 🔧 Troubleshooting

- **WebSocket connection failed (`wss://.../_event`):** Verify `cors_allowed_origins` in `ui/rxconfig.py` matches your exact Vercel domain with no trailing `/`, and ensure Render has deployed the latest commit.
- **Slow initial data load:** Check if the FastAPI backend is waking up from Render's free-tier sleep mode (takes ~30–60s).
- **Old frontend still hitting localhost:** Re-run `reflex export --frontend-only --no-zip` before running `npx vercel --prod .web/build/client`.

---

## 🗺️ Roadmap

- [ ] Add automated backtesting metrics and historical price comparison charts
- [ ] Add alerting triggers for threshold-based IEX price spikes
- [ ] Add Docker Compose setup for one-command local startup
- [ ] Add dashboard screenshot preview in `assets/dashboard.png`

---

## 👤 Author

**Dev Upadhyay**
- GitHub: [@shamorai](https://github.com/shamorai)
