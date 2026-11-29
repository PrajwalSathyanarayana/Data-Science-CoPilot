# Strata: AI-Powered Data Science Assistant

[![tests](https://github.com/PrajwalSathyanarayana/strata/actions/workflows/tests.yml/badge.svg)](https://github.com/PrajwalSathyanarayana/strata/actions/workflows/tests.yml)

Upload a CSV or Excel file and get a data science report: exploratory analysis, anomaly detection, charts,
plain-language insights, what to test next and which models to try, as a web page, a PDF and a re-check notebook.

**Every number in a report is calculated by Python.** The AI (Claude) reads compressed summaries of what Python
measured and explains it in plain words. It writes tags like `{C10.1}` instead of numbers, and Python fills in the
real values, so a report can't contain a made-up, rounded or sign-flipped number.

> Status: the analysis backend is complete and tested. Accounts (Supabase) are being built; the React website and
> deployment follow. A live link will be added here once the site is up.

## What a report contains

- **Spotted in your data:** dates, long-tailed columns and rare outcomes found before any AI runs
- **Insights:** key findings first, then data quality, relationships, unusual values and trends, each with a plain
  headline, the technical details (the measure used) and the charts that show it
- **What to test next:** ideas the findings point to, each with a way to check it
- **Models to try:** real scikit-learn models chosen for this file, with cautions such as columns that leak the
  answer, or "not ready for a model" when the data can't support one
- **Downloads:** a PDF in the website's layout with the same charts, and a Jupyter notebook that re-computes every
  finding with short pandas code

## How it works

Python does everything that can be computed; Claude is used only where judgement or wording is needed, and every
AI answer is checked by Python before it is used. If the AI is unavailable, each step falls back to Python's own
output, so a report always comes out.

```mermaid
flowchart TD
    U([Upload CSV / Excel]) --> L[Read the file<br/>encoding, separators, units]
    L --> FC[File check<br/>target verdicts, questions]
    FC --> D[Spot columns worth attention<br/>dates, long tails, rare classes]
    D --> P[Planner<br/>target, focus, column labels]
    P --> T[Analysis tools in parallel<br/>missing values, outliers, relationships]
    T --> C[Charts<br/>counted by pandas]
    C --> F[Fact sheet<br/>every number tagged]
    F --> I[Insight writer<br/>writes tags, never numbers]
    I --> K[Python checks<br/>tags, links, length; one retry]
    K --> S[Screener<br/>off-topic or injected text]
    S --> R[Critic<br/>wording vs facts, two rounds]
    R --> H[Hypotheses and models<br/>scikit-learn names only]
    H --> N[Notebook<br/>re-checks every finding]
    N --> PDF[PDF report<br/>the website's own charts]
    PDF --> W([Report page, PDF, notebook])

    classDef offline fill:#E8F5E9,stroke:#2E7D32,color:#1B5E20
    classDef online fill:#E3F2FD,stroke:#1565C0,color:#0D47A1
    class L,FC,D,T,C,F,K,N,PDF offline
    class P,I,S,R,H online

    click L "backend/utils/file_handler.py" "File loading"
    click FC "backend/agents/file_check.py" "File and target check"
    click D "backend/agents/planner.py" "Column detection"
    click P "backend/agents/planner.py" "Planner"
    click T "backend/agents/orchestrator.py" "Orchestrator"
    click C "backend/tools/visualization_analyzer.py" "Charts"
    click F "backend/agents/insight_context.py" "Fact tagging"
    click I "backend/agents/insight_generator.py" "Insight writer"
    click K "backend/agents/insight_checks.py" "Checks"
    click S "backend/agents/insight_screener.py" "Screener"
    click R "backend/agents/critic.py" "Critic"
    click H "backend/agents/hypothesis.py" "Hypotheses and models"
    click N "backend/tools/notebook_generator.py" "Notebook"
    click PDF "backend/utils/report_builder.py" "PDF"
```

Green steps run offline in Python and cost nothing; blue steps call Claude. Click a step to open its code.

| Step | Model | What it decides |
|---|---|---|
| Planner | Claude Opus | Focus columns, a target to predict, readable column labels |
| Insight writer | Claude Opus | The findings worth knowing, in plain and technical words |
| Screener | Claude Haiku | Removes off-topic, promotional or injected text |
| Critic | Claude Haiku | Rewords insights that misread a fact, claim a cause, or are unclear |
| Hypotheses and models | Claude Opus | What to test next and which models suit this file |

## Design choices worth knowing

- **Numbers by reference:** the AI copies tags from a fact sheet; Python fills in the values and refuses any digit
  the AI typed itself. Rewrites by the critic go through the same checks.
- **Every AI answer is validated:** Pydantic models plus checks against the real file (column names, model names
  from the installed scikit-learn, chart IDs). A rejected item is sent back once with its errors.
- **Prompt-injection defence:** file content is passed as data inside tagged blocks, text that could close a tag
  is neutralised, links and HTML are refused, and a separate screener reads the final wording.
- **Privacy by design:** the browser receives a public report only; model names, token counts, costs and the
  review's history stay on the server. Downloads use signed links that expire after an hour.
- **Safe to run in public:** report limits per user and a monthly spending cap; failures that are ours are refunded.

## Stack

- **Backend:** FastAPI, Python 3.12
- **Data:** pandas, numpy, scipy, scikit-learn
- **AI:** Claude API (Opus for analysis and writing, Haiku for screening and review)
- **Charts:** Plotly; the PDF embeds the same Plotly figures as vector graphics (Kaleido)
- **PDF and notebook:** fpdf2 with pypdf, nbformat
- **Validation:** Pydantic v2
- **Accounts and storage:** Supabase (Auth, Postgres with row level security, private storage), in progress
- **Frontend:** React, planned
- **CI:** GitHub Actions on Windows and Linux; every test and smoke script runs on each push, with no real AI calls

## API

| Method | Path | What it does |
|---|---|---|
| POST | `/api/preview` | Reads a chosen file (no AI) and returns every column's verdict as a target and only the questions this file needs. Keeps the file for an hour |
| POST | `/api/analyze` | Starts an analysis from the preview (or a file). A column that can't be predicted is refused here, before anything runs. Answers at once with a report ID |
| GET | `/api/status/{report_id}` | Progress, then the report and signed download links |
| GET | `/api/download/{report_id}/{file}` | `report.pdf` or `notebook.ipynb`, only with a signed, unexpired link |
| GET | `/api/health` | Health check |

The interactive API page is at `/docs` when the server runs.

## Setup

```bash
git clone https://github.com/PrajwalSathyanarayana/strata.git
cd strata

python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # macOS / Linux

pip install -r requirements-dev.txt
python -c "import plotly.io as pio; pio.get_chrome()"   # headless Chrome for the PDF's charts

cp .env.example .env           # then fill in the values
```

## Running

```bash
python -m uvicorn backend.app:app --reload --port 5000
```

## Tests

```bash
python -m pytest tests/ -q                       # unit and regression tests (no real AI calls)
python -m scripts.smoke.smoke_insight_generator  # one module's smoke script, printing expected vs actual
```

Tests use a scripted stand-in for Claude, so they are free and run offline. Each module also has a smoke script
in `scripts/smoke/`; a few accept `--live` for a real, paid run.

## Project structure

```
backend/
  agents/     planner, insight writer, screener, critic, hypotheses, file check
  tools/      dataset inspector, missing values, outliers, relationships, charts, notebook
  utils/      file loading, LLM client, PDF builder, chart export, limits, report store
  routes/     preview, analyze, status, download, health
  db/         accounts database interface (Supabase, and an in-memory version for tests)
  models/     Pydantic models
supabase/     database schema with row level security
scripts/      smoke scripts and developer tools
tests/        tests and the sample datasets
legal/        privacy policy and terms (drafts)
```
