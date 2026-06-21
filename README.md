# Product Analyzer — AI-Powered Product Research System

An AI-driven pipeline that takes a CSV list of product names and automatically enriches each one with price, image, technical specifications, manufacturer, part number, and a purchase link — by searching the web, extracting structured data with an LLM, and scoring candidate sources for reliability.

The system combines **multi-source web search**, **LLM-based extraction (Google Gemini)** with a **regex fallback**, a **confidence-based scoring engine**, and **concurrent processing**, served behind a Flask REST API with an Nginx-fronted web UI and full Docker/CI-CD packaging.

---

## Features

- **AI-powered extraction** — Google Gemini parses raw HTML into a strict JSON product schema, with a regex-based fallback when no API key is configured or the model fails.
- **Multi-source search** — DuckDuckGo retrieves candidate product pages per query.
- **Confidence scoring** — each candidate is scored on name similarity, data completeness (price, image, brand, attributes), and **domain trust weights** (manufacturers and major retailers ranked higher); the highest-scoring source wins.
- **Concurrent processing** — candidate URLs per product are fetched and extracted in parallel via a thread pool.
- **CSV / JSON export** — results are downloadable in flattened CSV or structured JSON.
- **Asynchronous tasks** — uploads run as background tasks with real-time progress polling and cancellation.
- **Production-ready** — Dockerized backend + frontend, automated CI/CD, health checks, structured logging.

---

## Architecture

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────────┐
│   Frontend      │    │    Backend      │    │   External APIs     │
│   (Nginx)       │────│   (Flask)       │────│   DuckDuckGo Search │
│   Port: 8080    │    │   Port: 5000    │    │   Google Gemini     │
└─────────────────┘    └─────────────────┘    └─────────────────────┘
```

**Per-product pipeline:**

```
product name
   │
   ▼
DuckDuckGo search ──▶ candidate URLs
   │
   ▼  (parallel, thread pool)
fetch HTML ──▶ Gemini extract (JSON)  ──fallback──▶ regex extract
   │
   ▼
score each candidate (name similarity × data completeness × domain trust)
   │
   ▼
select best source ──▶ structured result + confidence
```

---

## Tech Stack

| Area              | Tools |
|-------------------|-------|
| Backend / API     | Flask, Flask-CORS, Waitress / Gunicorn |
| LLM extraction    | Google Generative AI (Gemini) |
| Web search        | DuckDuckGo (`ddgs`) |
| Data handling     | pandas, CSV/JSON |
| Concurrency       | `ThreadPoolExecutor`, threading |
| HTTP / resilience | requests with retry adapter |
| Frontend          | Static HTML + Nginx reverse proxy |
| Packaging         | Docker, docker-compose |
| CI/CD             | GitHub Actions |
| Python            | 3.12 |

---

## Getting Started

### With Docker (recommended)

```bash
# 1. Clone
git clone https://github.com/nurlan-abdullazada/Product-Analyzer-.git
cd Product-Analyzer-

# 2. Configure
cp config.env.example config.env
# set GOOGLE_API_KEY in config.env (optional — without it, regex fallback is used)

# 3. Run
docker-compose up --build -d
```

| Service      | URL                     |
|--------------|-------------------------|
| Frontend     | http://localhost:8080   |
| Backend API  | http://localhost:5000   |

### Production

```bash
docker-compose -f docker-compose.prod.yml up -d
# or
chmod +x scripts/deploy.sh && ./scripts/deploy.sh
```

### Local development (without Docker)

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

python app.py                 # backend on :5000
python -m http.server 8080    # frontend on :8080 (separate terminal)
```

---

## Configuration

Obtain a Gemini API key from [Google AI Studio](https://aistudio.google.com/app/apikey) and set it in `config.env`.

| Variable          | Description                       | Default     |
|-------------------|-----------------------------------|-------------|
| `GOOGLE_API_KEY`  | Gemini API key (optional)         | None        |
| `FLASK_ENV`       | Flask environment                 | production  |
| `LOG_LEVEL`       | Logging level                     | INFO        |
| `HTTP_TIMEOUT`    | HTTP request timeout (seconds)    | 30          |
| `MAX_WORKERS`     | Concurrent worker threads         | 4           |
| `MAX_CONTENT_LENGTH` | Max upload size (bytes)        | 50 MB       |

> Without a `GOOGLE_API_KEY`, the system runs in **regex-only** extraction mode.

---

## Usage

### 1. Prepare a CSV

```csv
SS,Material_Adi
1,Samsung Galaxy S23
2,iPhone 15 Pro Max
3,Logitech MX Master 3
```

Supported product-name columns: `Material_Adi`, `Məhsul`, `Product`, `Name` (auto-detected).

### 2. Run the analysis

Upload the CSV, start the job, watch real-time progress, then download the results as JSON or CSV.

### 3. Output fields per product

`found_product_name`, `price`, `currency`, `image_url`, `purchase_link`,
`manufacturer_name`, `part_number`, `attributes`, `unspsc_code`, `confidence`, `source_domain`.

---

## API

| Method | Endpoint                  | Description |
|--------|---------------------------|-------------|
| `GET`  | `/health`                 | Health check |
| `POST` | `/upload`                 | Upload a CSV and start a task |
| `GET`  | `/progress/<task_id>`     | Task progress |
| `GET`  | `/results/<task_id>`      | Analysis results |
| `GET`  | `/results/<task_id>.json` | Download JSON |
| `GET`  | `/results/<task_id>.csv`  | Download CSV |
| `POST` | `/cancel/<task_id>`       | Cancel a running task |
| `GET`  | `/stats`                  | System statistics |

**Example response:**

```json
{
  "data": [
    {
      "found_product_name": "Samsung Galaxy S23 128GB",
      "price": 1299.99,
      "currency": "USD",
      "image_url": "https://example.com/image.jpg",
      "purchase_link": "https://example.com/buy",
      "manufacturer_name": "Samsung",
      "confidence": 8.5,
      "source_domain": "samsung.com"
    }
  ],
  "meta": { "total_rows_in_csv": 100, "unique_names": 95, "processing_errors": 2 }
}
```

---

## Rate Limits

- **DuckDuckGo:** ~30 requests/minute
- **Google Gemini:** 15 RPM (free tier)
- **Concurrent tasks:** 4 (configurable)

---

## Roadmap

- [ ] Redis caching layer
- [ ] Improved rate limiting
- [ ] Real-time updates via WebSocket
- [ ] Price tracking and alerts

---

## License & Author

Made by [Nurlan Abdullazada](https://github.com/nurlan-abdullazada).
