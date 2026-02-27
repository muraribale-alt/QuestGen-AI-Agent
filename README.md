# QuestGen AI Agent

QuestGen AI Agent is a full-stack, RAG-powered question generator that ingests PDFs, indexes them with hybrid chunking, and generates high-quality questions with citations. It includes a modern two-panel UI, streaming responses, and advanced technical mode for equation-heavy, PhD-level prompts.

## What This Project Does

- Ingests PDFs (local or upload) and builds a searchable knowledge base
- Uses hybrid chunking (structural + semantic) with configurable token sizes and overlap
- Stores metadata (title, section heading, page number, content type) for precise citations
- Embeds chunks with OpenAI or Gemini and stores them in Qdrant
- Retrieves relevant chunks with hybrid retrieval (keyword + vector)
- Generates questions with optional “Technical Mode” for deeper, equation-rich outputs
- Streams responses in real time and displays citations in the UI

## Architecture Diagram

```mermaid
flowchart TB
  U[User] --> UI[Next.js Frontend]
  UI -->|/agent UI & stream| UIA[Agent Page]
  UI -->|/chat ingest UI| UIC[Ingest Page]
  UIA -->|SSE POST /v1/agent/stream| API[FastAPI Backend]
  UIC -->|POST /v1/ingest or /v1/ingest/local| API
  API -->|list books /v1/books| UI

  subgraph Backend Services
    API
    REDIS[Redis Broker]
    CEL[Celery Worker]
    DB[(SQLite app.db)]
    FILES[(Local File Store)]
    QD[(Qdrant Vector DB)]
  end

  API -->|enqueue ingest job| REDIS
  REDIS --> CEL
  CEL -->|store job + metadata| DB
  CEL -->|save files| FILES
  CEL -->|chunk + embed| EMB[Embedding Pipeline]

  subgraph Parsing & OCR
    GROBID[GROBID (structure)]
    PYM[PyMuPDF (fallback)]
    OCR[OCR (text)]
    PIX[Pix2Tex (equations)]
  end

  EMB --> GROBID
  EMB --> PYM
  EMB --> OCR
  EMB --> PIX
  EMB -->|chunk + overlap| CH[Hybrid Chunking]
  CH -->|vectorize| VEC[OpenAI/Gemini Embeddings]
  VEC -->|write points| QD
  CH -->|store chunk metadata| DB

  API -->|hybrid retrieve (keyword+vector)| QD
  API -->|fetch chunk metadata| DB
  API -->|build context + prompt| GEN[LLM Generation]
  GEN -->|OpenAI/Gemini Chat| API
  API -->|stream responses + citations| UIA

  subgraph Observability
    LOGS[backend_data/logs]
  end
  API --> LOGS
  CEL --> LOGS
```

## Key Features

- Two-panel UI with live configuration controls and chat output
- PDF ingestion pipeline with GROBID + PyMuPDF fallback
- Optional equation OCR (Pix2Tex) and OCR text fallback
- RAG with Qdrant vector store + SQLite metadata
- Streaming SSE responses
- Structured output rendering with Markdown + LaTeX (KaTeX)
- Citation display with page/section/chunk details
- Technical Mode toggle for advanced questions

## Tech Stack

- **Frontend:** Next.js, React, Tailwind CSS, Framer Motion
- **Backend:** FastAPI, Uvicorn
- **Async Tasks:** Celery + Redis
- **Vector DB:** Qdrant
- **RAG & Parsing:** GROBID, PyMuPDF, OCR
- **LLMs:** OpenAI (gpt-4o), Gemini (gemini-1.5-pro-latest)
- **Embeddings:** text-embedding-3-small / text-embedding-004
- **Database:** SQLite (`backend/backend_data/app.db`)

## Requirements

- Node.js 18+
- Python 3.10+ (3.11 recommended)
- Docker (for Redis, Qdrant, GROBID)
- OpenAI and/or Gemini API keys

## Project Structure

```
QuestGen-AI-Agent/
├── backend/
│   ├── app/
│   │   ├── agents/          # Prompting and generation logic
│   │   ├── api/             # FastAPI routers
│   │   ├── rag/             # Chunking, embeddings, retrieval
│   │   ├── storage/         # SQLite repository + file store
│   │   ├── worker/          # Celery tasks
│   │   └── main.py          # FastAPI app entry
│   ├── backend_data/        # SQLite DB, books, logs, files
│   └── requirements.txt
├── code/
│   ├── app/                 # Next.js app router
│   ├── components/          # UI components
│   └── next.config.ts
└── README.md
```

## Local Setup

### 1) Start infra (Docker)

```
sudo docker run -d --name redis -p 6379:6379 redis:7
sudo docker run -d --name qdrant -p 6333:6333 -v qdrant_data:/qdrant/storage qdrant/qdrant
sudo docker run -d --name grobid -p 8070:8070 grobid/grobid:0.7.2
```

### 2) Backend

```
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 3) Celery worker

```
cd backend
source .venv/bin/activate
celery -A app.worker.celery_app.celery_app worker --loglevel=info
```

### 4) Frontend

```
cd code
npm install
npm run dev
```

Open `http://localhost:3000`

## Environment Variables

### `backend/.env`

```
OPENAI_API_KEY=...
GEMINI_API_KEY=...

ALLOW_LOCAL_INGEST=true
GROBID_ENABLED=true
GROBID_URL=http://localhost:8070
QDRANT_URL=http://localhost:6333

CHUNK_MIN_TOKENS=512
CHUNK_MAX_TOKENS=1024
CHUNK_OVERLAP_TOKENS=128
MAX_CONTEXT_CHUNKS=20
EMBEDDING_BATCH_SIZE=64
```

### `code/.env.local`

```
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
```

## Ingest a PDF (Local)

```
curl -X POST http://localhost:8000/v1/ingest/local \
  -H "Content-Type: application/json" \
  -d '{"paths":["/absolute/path/to/file.pdf"],"provider":"openai","book_title":"My Book"}'
```

Check status:

```
curl http://localhost:8000/v1/ingest/<JOB_ID>
```

## Re-ingest Cleanly (Reset)

```
curl -X DELETE http://localhost:6333/collections/questgen_chunks
rm -f backend/backend_data/app.db
```

Then run ingest again.

## API Endpoints (Backend)

- `POST /v1/ingest` — upload files
- `POST /v1/ingest/local` — ingest local files
- `GET /v1/ingest/{job_id}` — job status
- `GET /v1/books` — list indexed books
- `POST /v1/agent/stream` — stream question generation

## Deployment (GCP Quick Guide)

1. Create a VM (Ubuntu), open ports **3000** and **8000**.
2. Install Docker, Node, Python.
3. Start Redis/Qdrant/GROBID containers.
4. Run backend + Celery in the VM.
5. Build and start frontend:
   ```
   npm run build
   npm start -- --port 3000
   ```
6. Set `NEXT_PUBLIC_API_BASE_URL` to `http://<VM_EXTERNAL_IP>:8000`.

Only ports **3000** and **8000** need to be public. Keep Qdrant (6333) and GROBID (8070) private.

## Notes

- Citations are generated from indexed chunks and may need verification for critical content.
- “Retrying request to /embeddings” logs are normal backoff during embedding creation.

## License

Private / internal use unless specified by the repository owner.
