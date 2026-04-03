# ComplianceAI

AI-powered regulatory compliance checker for healthcare organizations.

Upload a regulatory document, and ComplianceAI automatically extracts every requirement, checks each one against your policy library, and tells you what's met, what's partially met, and what's missing — with exact policy quotes as evidence.

## Live Demo

**http://100.53.148.167:8000**

## How It Works

### Pipeline 1: Build Knowledge Base
1. Upload policy PDFs
2. GPT-4o extracts structured provisions (obligations, actors, thresholds, exact quotes)
3. Stored in SQLite (keyword search) + ChromaDB (semantic search)

### Pipeline 2: Compliance Check
For each requirement:
1. **Search Term Extraction** — GPT-4o-mini generates optimal search queries
2. **Multi-Strategy Search** — semantic + keyword + topic-filtered search, merged and ranked
3. **Raw Text Retrieval** — reads original policy pages to catch content missed during extraction
4. **Compliance Judgment** — GPT-4o determines met/partial/not_met with evidence
5. **Safety Net** — prevents false negatives using similarity scores

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Backend | Python, FastAPI |
| Frontend | Next.js, Tailwind CSS, shadcn/ui |
| LLM | OpenAI GPT-4o / GPT-4o-mini |
| Vector Search | ChromaDB |
| Database | SQLite |
| PDF Processing | PyMuPDF |
| Deployment | AWS EC2 |

## Getting Started

### Prerequisites
- Python 3.9+
- Node.js 20+
- OpenAI API key

### Setup

```bash
# Backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Create .env
echo "OPENAI_API_KEY=your-key-here" > .env

# Frontend
cd frontend
npm install
npx next build
cd ..

# Run
uvicorn main:app --host 0.0.0.0 --port 8000
```

Open http://localhost:8000

## Project Structure

```
├── main.py              # FastAPI app + static file serving
├── config.py            # Configuration
├── models.py            # Pydantic data models
├── database.py          # SQLite operations
├── dependencies.py      # OpenAI + ChromaDB initialization
├── jobs.py              # In-memory job tracking
├── routers/
│   ├── upload.py        # POST /api/upload (compliance check)
│   ├── jobs.py          # GET /api/jobs/{id} (results + SSE)
│   ├── policies.py      # Policy CRUD + batch upload
│   └── index.py         # Full indexing from directory
├── services/
│   ├── pdf.py           # PDF text extraction
│   ├── indexing.py      # Policy → provisions pipeline
│   ├── extraction.py    # Requirement extraction (structured + narrative)
│   ├── compliance.py    # 5-step compliance checking pipeline
│   └── tools.py         # Multi-strategy search implementation
└── frontend/            # Next.js app
```

## Author

Jason Wei
