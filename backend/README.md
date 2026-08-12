# FastAPI Backend

This backend serves the React frontend from PostgreSQL.

## Run

```bash
cd retail-stockout-early-warning
DATABASE_URL=postgresql:///retail_stockout .venv/bin/uvicorn backend.app.main:app --reload --port 8000
```

API docs:

```text
http://localhost:8000/docs
```

The React frontend reads this API through `VITE_API_BASE_URL`.

## Ollama hybrid RAG assistant

The `/api/assistant` endpoint uses the shared `shelfsignal_rag` package (FAISS semantic retrieval plus BM25 and authority weighting). It reads local project artifacts and does not require PostgreSQL. Build or refresh it with:

```bash
backend/.venv/bin/python -m shelfsignal_rag.cli build
```

```text
User question
→ retrieve local JSON, Markdown, and selected CSV chunks with FAISS + BM25
→ send only the top evidence to Ollama
→ validate citations and risky business-impact claims
→ return a structured grounded response
```

It retrieves from:

- `reports/tables/production_eval_results.json` (highest authority)
- `docs/rag_calculation_guide.md`
- current project explanation, metric, SHAP, and recommendation artifacts
- selected current `README.md` material

`docs/rag_calculation_guide.md` is prioritized for questions about historical loss attribution, actionable coverage, precision, recall, warning days, and thresholds.

Start Ollama:

```bash
ollama serve
ollama pull llama3.2
```

Optional environment variables:

```bash
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=llama3.2
```

If Ollama is offline, the endpoint returns the retrieved evidence and a clear unavailable message instead of inventing an answer.

Check RAG and Ollama status:

```text
http://localhost:8000/api/rag/status
```
