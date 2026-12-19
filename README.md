# AI-Powered Journal-to-LaTeX Automation Platform (AutoLaTeX)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688.svg)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/Frontend-React%2019-61DAFB.svg)](https://react.dev/)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

**AutoLaTeX** is an open-source, **local-first** web platform that transforms academic manuscripts (`.pdf`, `.docx`, and drafts) into **compilable, journal-ready LaTeX packages**.

Unlike naive LLM wrappers that rewrite an entire paper in a single prompt—often dropping sections, mangling equations, or hallucinating references—AutoLaTeX uses a **structure-first, fidelity-checked pipeline**:

> **Source Structure First → Canonical Document IR → Template AST Mapping → Hybrid AI + Deterministic Generation → Fidelity & Compile Verification**

It runs with local open-weight models via **Ollama** by default (preserving manuscript privacy), with optional support for **OpenAI** and **Google Gemini**.

---

## Table of Contents

- [Key Features](#key-features)
- [Architecture](#architecture)
- [Built-in Journal Templates](#built-in-journal-templates)
- [Tech Stack](#tech-stack)
- [Repository Structure](#repository-structure)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [API Overview](#api-overview)
- [Testing & Linting](#testing--linting)
- [Known Limitations & Roadmap (GSoC 2027 / INCF)](#known-limitations--roadmap-gsoc-2027--incf)
- [Contributing & AI Policy](#contributing--ai-policy)
- [License & Third-Party Assets](#license--third-party-assets)

---

## Key Features

### Document Extraction & Canonical IR
- **Structural PDF & DOCX parsing** (`PyMuPDF`, `pdfplumber`, `python-docx`, `mammoth`, `lxml`) preserving reading order, spatial bounding boxes, heading hierarchies, figures, tables, equations, footnotes, lists, and references.
- **Canonical `DocumentIR`** (`backend/app/models/document_ir.py`) acting as the single source of truth across parsing, classification, review, and generation.
- **OCR support** with pluggable Tesseract, EasyOCR, and Vision LLM engines (`backend/app/ocr/`).
- **Heading hierarchy reconstruction** (`heading_hierarchy.py`) that preserves source numbering depth rather than flattening or renaming author sections.

### Template Engine & Multi-Agent Formatting
- **Template AST** (`template_ast.py`) separating **locked structural regions** (`\documentclass`, preambles, macros, publisher environments) from **fillable content regions** (`title`, `author`, `abstract`, `keywords`, `body`, `references`, `acknowledgements`).
- **Custom template uploads** supporting `.zip`, `.tex`, `.cls`, and `.sty` packages via `template_analyzer.py`.
- **Specialized formatting agents** (`backend/app/agents/`) for authors, figures, tables, equations, references, and algorithms/pseudocode.
- **Reasoning-model planner & verifier** (`reasoning_planner.py`, `reasoning_verifier.py`) with automatic fallback to deterministic template filling if verification fails.
- **Content-fidelity safety net** (`content_fidelity.py`) comparing extracted section, figure, table, equation, author, and reference counts against the generated LaTeX.

### Citations & Scholarly Metadata
- **CrossRef DOI lookup** (`crossref_lookup.py`) to enrich extracted references with verified CSL-JSON metadata.
- **CSL citation formatting** (`csl_formatter.py` via `citeproc-py` / `citeproc-py-styles`) with **12 curated styles**: IEEE, APA 7th, Nature, ACM, MLA, Chicago (Author-Date), Springer (Author-Date), Springer (Vancouver/Numeric), IOP (Numeric), Elsevier (Harvard), ACS, and AMA.
- **In-place reference restyling** and document-wide citation style switching (`/reformat-references`, `/restyle-document`).

### Interactive Editing, AI Assistant & Compilation
- **Dual editor experience**: Code editor powered by **Monaco** (custom LaTeX syntax & structure helpers) alongside a rich visual editor built with **TipTap 3** and **KaTeX**.
- **Bounded ReAct AI editing loop** (`agent_loop.py`) allowing the assistant to inspect sections (`list_sections`, `read_section`, `search_latex`), propose anchored edits, and **compile-check edits before presenting diffs** (`latex/verify.py`).
- **Multi-provider LLM router** (`model_router.py`) with local hardware detection, Ollama status/install/pull helpers, and OpenAI/Gemini support.
- **LaTeX compilation engine** (`compiler.py`) supporting `tectonic` (on-demand package fetching) and TeX Live (`latexmk`, `xelatex`, `pdflatex`), including automatic conversion of unsupported embedded images (e.g., TIFF → PNG).
- **Pre-flight validation & export**: Readiness checks (`/api/v1/validate`), PDF streaming, project versioning, and export bundles (`PDF`, `TEX`, `ZIP`, `BIB`).

---

## Architecture

```mermaid
flowchart LR
    A["Input Manuscript (PDF / DOCX / Scanned)"] --> B["Structural Parsers & OCR"]
    B --> C["Canonical DocumentIR"]
    C --> D["Heading Hierarchy & Classification Review"]
    T["Journal Template (.tex / .cls / .zip)"] --> E["Template Analyzer & Template AST"]
    D --> F["Mapping & Formatting (Deterministic + AI Agents)"]
    E --> F
    R["CrossRef DOI + CSL (citeproc-py)"] --> F
    F --> G["Content-Fidelity Gate"]
    G --> H["Monaco / TipTap + ReAct AI Assistant"]
    H --> I["LaTeX Compiler (tectonic / latexmk / xelatex)"]
    I --> J["Interactive PDF Preview & Export (PDF / TEX / ZIP / BIB)"]
```

---

## Built-in Journal Templates

Seeded automatically on backend startup from `backend/app/journal_templates/` (see `app/main.py`):

| Name | Publisher | Document Class | Family Key |
| --- | --- | --- | --- |
| IEEE Conference | IEEE | `\documentclass[conference]{IEEEtran}` | `ieee` |
| IEEE Photonics Journal | IEEE | `\documentclass[]{IEEEphot}` | `ieee_photonics` |
| Bare Adv | IEEE | `\documentclass[10pt,journal,compsoc]{IEEEtran}` | `ieee_bare_adv` |
| Bare Jrnl Transmag | IEEE | `\documentclass[journal,transmag]{IEEEtran}` | `ieee_bare_jrnl_transmag` |
| ACM SIGCONF | ACM | `\documentclass[sigconf]{acmart}` | `acm` |
| ACM Manuscript (Review) | ACM | `\documentclass[manuscript,screen,review]{acmart}` | `acm_manuscript` |
| Springer Journal | Springer Nature | `\documentclass[pdflatex,sn-mathphys-num]{sn-jnl}` | `springer` |
| Elsevier Journal | Elsevier | `\documentclass[preprint,12pt]{elsarticle}` | `elsevier` |
| Nature | Nature Publishing Group | `\documentclass[12pt]{article}` | `nature` |
| Global Science Today | Global Science Today | `\documentclass{gstarticle}` | `gstarticle` |
| Revista CUCEI (Spanish) | Universidad de Guadalajara | `\documentclass[11pt,letterpaper,twocolumn]{article}` | `revista_cucei` |

You can also upload custom `.zip`, `.tex`, `.cls`, or `.sty` templates through the **Template Manager**.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0 (async), Alembic |
| **Database** | SQLite (default local dev via `aiosqlite`), PostgreSQL (`asyncpg`, production) |
| **Document AI & OCR** | PyMuPDF (`fitz`), pdfplumber, `python-docx`, `mammoth`, `lxml`, Pillow, Tesseract, EasyOCR |
| **LLM Providers** | Ollama (local default), OpenAI (`gpt-4o`), Google Gemini (`gemini-2.0-flash`) |
| **Citations** | `citeproc-py`, `citeproc-py-styles`, CrossRef REST API (`httpx`) |
| **LaTeX Engine** | `tectonic` or TeX Live (`latexmk`, `xelatex`, `pdflatex`, `bibtex`) |
| **Task Queue (scaffolded)** | Celery + Redis |
| **Frontend** | React 19, Vite 8, Tailwind CSS 4, MUI 9, TanStack Query, React Router 7 |
| **Editors & Viewers** | Monaco Editor, TipTap 3, KaTeX, `react-pdf` / `pdfjs-dist` |

---

## Repository Structure

```text
AI-Powered-Journal-to-LaTeX-Automation-Platform/
├── backend/
│   ├── app/
│   │   ├── agents/             # Author, equation, figure, table, reference, algorithm agents
│   │   ├── ai/                 # Providers, model router, planner/verifier, ReAct loop, prompts
│   │   ├── api/v1/             # FastAPI routers (auth, upload, projects, templates, latex, exports, chat, validate, system)
│   │   ├── core/               # Config, security, exceptions, Celery app
│   │   ├── db/                 # Async SQLAlchemy engine, session, Base
│   │   ├── journal_templates/  # 11 built-in configs & publisher asset bundles
│   │   ├── latex/              # Compiler, generator, citation/table/figure helpers, self-verifier
│   │   ├── models/             # ORM models & canonical DocumentIR
│   │   ├── ocr/                # Tesseract, EasyOCR, Vision OCR engines
│   │   ├── repositories/       # Data access layer
│   │   ├── schemas/            # Pydantic request/response schemas
│   │   ├── services/           # PDF/DOCX parsers, TemplateAST, TemplateFiller, CSL, CrossRef, fidelity, exports
│   │   ├── workers/            # Reserved for Celery background tasks
│   │   └── main.py             # FastAPI app entrypoint & template seeding
│   ├── tests/                  # pytest test suite (8 modules)
│   ├── pyproject.toml          # pytest & ruff configuration
│   └── requirements.txt        # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── api/                # Axios API client
│   │   ├── components/         # AIChatPanel, SetupWizard, PDF viewer, TipTap visual editor
│   │   ├── contexts/           # AuthContext, ThemeContext
│   │   ├── pages/              # Dashboard, UploadCenter, ReviewClassification, LatexEditorPage, PdfPreviewPage, etc.
│   │   ├── utils/              # Monaco LaTeX config, structure helpers, constants
│   │   └── App.jsx             # App routes & providers
│   ├── package.json
│   └── vite.config.js
├── .env.example                # Environment variable template
├── Makefile                    # Convenience commands for dev, test, lint, migrations
├── README.md
├── CONTRIBUTING.md
├── AI_POLICY.md
└── LICENSE
```

---

## Getting Started

### Prerequisites
- **Python** `3.11+`
- **Node.js** `18+` and `npm`
- **LaTeX compiler** (at least one):
  - **[Tectonic](https://tectonic-typesetting.github.io/)** *(recommended on macOS/lightweight setups — downloads missing packages on demand)*, **or**
  - **Full TeX Live** (`latexmk`, `xelatex`, `pdflatex`, `bibtex`, plus `IEEEtran`, `elsarticle`, `acmart`).
- **OCR (optional, for scanned PDFs):** `tesseract` binary (or `easyocr`).
- **LLM backend:**
  - **[Ollama](https://ollama.com/)** *(recommended local default)* — e.g., `ollama pull llama3` (or another model matched to your hardware), **or**
  - An API key for **OpenAI** or **Google Gemini**.

### 1. Clone the repository

```bash
git clone https://github.com/PRIYANSHU2026/AI-Powered-Journal-to-LaTeX-Automation-Platform.git
cd AI-Powered-Journal-to-LaTeX-Automation-Platform
```

### 2. Configure environment variables

```bash
make setup-env
# Equivalent to: cp .env.example backend/.env
```

Edit `backend/.env` and at minimum change `SECRET_KEY` and set your preferred `LLM_PROVIDER` (`ollama`, `openai`, or `gemini`).

### 3. Install dependencies

Using `Makefile`:

```bash
make install
```

Or manually (recommended with a Python virtual environment):

```bash
# Backend
cd backend
python -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Frontend
cd ../frontend
npm install
```

### 4. Run database migrations (optional for dev)

Tables are created automatically on startup during development. For Alembic migrations:

```bash
make migrate
```

### 5. Start the application

Run backend and frontend in separate terminals (or use `make dev`):

```bash
# Terminal 1 — FastAPI backend (http://localhost:8000, Swagger UI at /docs)
make backend

# Terminal 2 — Vite React frontend
make frontend
```

Open the URL printed by Vite (typically `http://localhost:5173`), register a local account, complete the **Setup Wizard** if using Ollama, upload a manuscript (`.pdf`/`.docx`), review extracted sections, choose a journal template, generate LaTeX, edit, and compile to PDF.

---

## Configuration

Key settings in `backend/.env` (see [`.env.example`](.env.example) for full comments):

| Variable | Default | Description |
| --- | --- | --- |
| `DB_TYPE` | `sqlite` | `sqlite` (local dev) or `postgresql` (production) |
| `SQLITE_URL` | `sqlite:///./autolatex.db` | SQLite connection URI |
| `DATABASE_URL` | *(commented)* | PostgreSQL URI when `DB_TYPE=postgresql` |
| `REDIS_URL` | `redis://localhost:6379/0` | Optional Redis URL for Celery configuration |
| `SECRET_KEY` | `your-super-secret-key-...` | JWT signing key (**change before deploying**) |
| `LLM_PROVIDER` | `ollama` | `ollama`, `openai`, or `gemini` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server endpoint |
| `OLLAMA_MODEL` | `llama3` | Default text model for Ollama |
| `OLLAMA_VISION_MODEL` | `llava` | Default vision model for OCR/image tasks |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | *(empty)* / `gpt-4o` | Optional OpenAI credentials and model |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | *(empty)* / `gemini-2.0-flash` | Optional Gemini credentials and model |
| `LATEX_ENGINE` | `auto` | `auto`, `texlive`, `tectonic`, `xelatex`, or `pdflatex` |
| `OCR_ENGINE` | `tesseract` | `tesseract` or `easyocr` |
| `MAX_UPLOAD_SIZE_MB` | `100` | Maximum manuscript upload size |
| `AUTOLATEX_AI_FORMAT_DEADLINE_SECONDS` | `1200` | Wall-clock cap for sequential per-section AI formatting |
| `DEBUG` | `true` | Enables verbose debug logging |

---

## API Overview

All REST endpoints are mounted under `/api/v1` (interactive OpenAPI docs at `http://localhost:8000/docs`):

| Prefix | Purpose |
| --- | --- |
| `/api/v1/auth` | Register, login (JWT), current user profile |
| `/api/v1/upload` | File, document (`.pdf`/`.docx`), image upload & re-extraction |
| `/api/v1/projects` | CRUD, saved projects, and version history |
| `/api/v1/templates` | List built-in/journal/saved templates, upload custom packages, rename, delete |
| `/api/v1/latex` | Analyze, classify (rule & AI), fill template, generate/stream LaTeX, compile PDF, drafts, citations, OCR, model detection, AI enhance, CSL restyling |
| `/api/v1/chat` | ReAct AI editing/Q&A assistant and available model listing |
| `/api/v1/validate` | Pre-flight manuscript readiness validation |
| `/api/v1/exports` | Stream compiled PDF and download exported artifacts (`PDF`, `TEX`, `ZIP`, `BIB`) |
| `/api/v1/system` | Hardware profiling, Ollama status, install, and model pull |

---

## Testing & Linting

```bash
# Run backend tests with coverage
make test

# Backend tests only
make test-backend

# Run linters (ruff for Python, eslint for React)
make lint
```

Existing backend tests live in `backend/tests/` and cover:
- ReAct agent loop & JSON recovery (`test_agent_loop.py`)
- LaTeX compiler paths & asset handling (`test_compiler_paths.py`)
- Heading hierarchy reconstruction (`test_heading_hierarchy.py`)
- Template injection pipeline (`test_injection_pipeline.py`)
- Multi-agent pipeline (`test_multi_agent_pipeline.py`)
- Reasoning-model output handling (`test_reasoning_model_output.py`)
- Commented `.sty` environments (`test_comment_sty_envs.py`)
- Validation & self-verifier (`test_validator.py`)

---

## Known Limitations & Roadmap (GSoC 2027 / INCF)

This repository is under active development. Current known gaps and planned areas of improvement include:

- **Compliance engine gap:** `app/ai/compliance_checker.py` references `app.ai.constraint_engine.ConstraintEngine`, which is not yet implemented.
- **Persistent IR element IDs:** Some formatting agents fall back to ephemeral `id(dict)` object identities when an element lacks an `id`; deterministic persistent IDs are planned.
- **LLM provider consistency:** `AuthorAgent` and `TemplateAnalyzer` still reference `OllamaProvider` directly rather than routing through the unified provider factory.
- **Background task workers:** Celery + Redis are configured (`app/core/celery_app.py`), while `app/workers/` is still awaiting task implementations.
- **Modularization & benchmark suite:** Splitting large modules (`latex.py`, `template_filler.py`, `compiler.py`, `LatexEditorPage.jsx`), unifying duplicated PDF/DOCX heading patterns, and adding an automated open-access scientific PDF/DOCX benchmark corpus.
- **Higher-fidelity scientific extraction:** Local math-OCR for image-based equations, `booktabs`/merged-cell/`siunitx` tables, `.wmf`/`.emf` → vector `.pdf` conversion, and richer algorithm formatting.
- **Scholarly & open-science publishing features:** Real `.bib`/BibLaTeX generation & Zotero sync, multi-source reference verification (OpenAlex/PubMed/arXiv), SyncTeX bidirectional editor↔PDF navigation, `latexdiff` revision mode, FAIR/ORCID/ROR/CRediT/RRID validation, and open-science/neuroscience templates (bioRxiv, Frontiers, eLife, PLOS, Imaging Neuroscience, JOSS).

Interested in contributing or participating in **GSoC 2027**? Check [`CONTRIBUTING.md`](CONTRIBUTING.md) and our [`AI_POLICY.md`](AI_POLICY.md).

---

## Contributing & AI Policy

- Read **[`CONTRIBUTING.md`](CONTRIBUTING.md)** for setup, coding standards, PR checklists, and how to add new templates or agents.
- Read **[`AI_POLICY.md`](AI_POLICY.md)** for rules on using AI coding tools when contributing **and** how AutoLaTeX uses AI responsibly in academic publishing.

---

## License & Third-Party Assets

- Platform source code is licensed under the **[MIT License](LICENSE)**.
- Third-party journal class, style, and bibliography files bundled under `backend/app/journal_templates/assets/` (such as publisher `.cls`/`.bst` templates) remain the property of their respective authors and publishers and are governed by their own upstream licenses (e.g., LPPL or publisher terms).

