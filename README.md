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

<p align="center">
  <img src="docs/assets/conversion-demo.gif" alt="AutoLaTeX manuscript-to-LaTeX conversion walkthrough" width="900" />
</p>

---

## Table of Contents

- [Key Features](#key-features)
- [Architecture](#architecture)
- [Built-in Journal Templates](#built-in-journal-templates)
- [Tech Stack](#tech-stack)
- [Repository Structure](#repository-structure)
- [Getting Started](#getting-started)
- [User Manual](#user-manual)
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

<p align="center">
  <img src="docs/assets/architecture.gif" alt="AutoLaTeX local-first working architecture" width="900" />
</p>

<details>
<summary>View text-based Mermaid architecture diagram</summary>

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

</details>

> The animations above are reproducibly generated from `scripts/generate_gifs/build_all.py` (uses `Pillow`, `numpy`, and `imageio`; see `docs/assets/architecture-preview.png` for a static poster).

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

## User Manual

A complete, illustrated **10-step visual guide** from uploading a draft manuscript to exporting a compiled, journal-ready LaTeX package.

| Step | Section | Step | Section |
| --- | --- | --- | --- |
| 1 | [The Dashboard](#1-the-dashboard-dashboard) | 6 | [LaTeX Editor Workspace](#6-latex-editor-workspace-editor) |
| 2 | [Upload Center](#2-upload-center-upload) | 7 | [Compilation & AI Assistant](#7-compilation-logs--the-ai-assistant-editor) |
| 3 | [Document Blueprint & AI Status](#3-review--classification--document-blueprint--ai-status) | 8 | [PDF Preview & Export](#8-pdf-preview--submission-export-preview) |
| 4 | [Section Editing & AI Enhancement](#4-review--classification--section-editing--ai-enhancement) | 9 | [CrossRef & Citation Styles](#9-crossref-integration--citation-styles) |
| 5 | [Template Library & Manager](#5-template-library--template-manager-templates) | 10 | [Global Settings](#10-global-settings-settings) |

### 1. The Dashboard (`/dashboard`)

Your project command center — a live overview of every manuscript conversion pipeline, quick workflow steps, and recent projects.

<p align="center">
  <img src="docs/assets/user-manual/01-dashboard.jpg" alt="Section 1: The Dashboard overview with navigation sidebar, project stats, and workflow shortcuts" width="880" />
</p>

- **What it does:** Spins up isolated project workspaces (auto-named on first upload), displays color-coded status badges (**Compiled**, **Processing**, **Failed**), supports one-click resume (restoring unsaved LaTeX edits), and provides sidebar navigation across **Dashboard**, **Upload Center**, **Templates**, **Journal Library**, **LaTeX Editor**, **PDF Preview**, **History**, **Saved Projects**, **Settings**, **Light/Dark Mode**, and **Logout**.
- **Key controls:** **`+ New LaTeX Project`** (creates workspace and opens Upload Center), **Open / Resume** (returns to Editor or Review), and **Delete** (trash icon to remove a project permanently).

### 2. Upload Center (`/upload`)

The intake engine where raw manuscripts and separate figure assets are ingested and prepared for structural parsing.

<p align="center">
  <img src="docs/assets/user-manual/02-upload-center.jpg" alt="Section 2: Upload Center supporting drag-and-drop multi-format batch upload and template quick-select" width="880" />
</p>

- **What it does:** Supports drag-and-drop or file-picker batch uploads up to **100 MB** across `.pdf`, `.docx`, `.md`, `.txt`, and images (`.png`, `.jpg`, `.svg`). `.docx` preserves heading metadata best. Automatically extracts text, locates images, detects tables, isolates equations, creates a project named after your primary document, and offers quick target-journal selection (**IEEE**, **Springer**, **ACM**, **Elsevier**, **Nature**).
- **Key controls:** **Browse Files / Drag-and-Drop**, **`X`** (remove file before processing), **Upload More Files**, and **Review Classification & PDF**.

### 3. Review & Classification — Document Blueprint & AI Status

Before generating LaTeX, AutoLaTeX breaks your manuscript into a structured, inspectable blueprint alongside a live document preview.

<p align="center">
  <img src="docs/assets/user-manual/03-document-blueprint-ai-status.jpg" alt="Section 3: Review and Classification screen showing Ollama status, Paper Title/Author metadata, and Document Blueprint" width="880" />
</p>

- **What it does:** Displays **Ollama Connection Status** (active local LLM and OCR/Vision model), the full **Document Blueprint** in reading order with original numbering and nesting preserved, and extracted **`PAPER TITLE`** / **`AUTHORS`** metadata fields fed directly into the LaTeX preamble.
- **Why it matters:** Verifying the hierarchy, title, and authors here avoids unnecessary re-compiles later. An active Ollama connection unlocks the AI formatting helpers in the next step.

### 4. Review & Classification — Section Editing & AI Enhancement

Inspect and correct automated parsing **before** it turns into LaTeX code.

<p align="center">
  <img src="docs/assets/user-manual/04-section-editing-ai-enhancement.jpg" alt="Section 4: Editing detected sections, AI Table/List/Format converters, and reviewing extracted equations, tables, and figures" width="880" />
</p>

- **What it does:** Tags every block (`Abstract`, `Introduction`, `Literature Review`, `Methodology`, etc.) with an editable category dropdown; exposes per-section AI helpers when Ollama is connected (**AI Table Converter**, **AI List Converter**, **AI LaTeX Format Fix**); lists **Detected Equations**, **Detected Tables**, and **Uploaded Images** (included via `\includegraphics`); and supports **Re-extraction** from the original file.
- **Key controls:** **`+ Add Section`**, **Edit Content** (pencil icon), **AI Action Icons** (table / list / magic wand), **Delete Section** (trash icon), and **Merge Up / Merge Down** where available.

### 5. Template Library & Template Manager (`/templates`)

The formatting engine bridging your verified manuscript structure and publisher-specific LaTeX rules.

<p align="center">
  <img src="docs/assets/user-manual/05-template-library.jpg" alt="Section 5: Template Manager for uploading custom .zip/.tex/.cls/.sty templates and inspecting the Template Knowledge Graph" width="880" />
</p>

- **What it does:** Hosts built-in publisher templates alongside custom uploads (`.zip`, `.tex`, `.cls`, `.sty`, `.bst`, `.bib`). Uploaded packages are extracted, analyzed for main `.tex` and `\input{}`/`\include{}` dependencies, and converted into a **Template Knowledge Graph** showing document class, publisher, bibliography/citation style, detected features, required sections, environments, and bundled files.
- **Key controls:** **`All` / `Built-in` / `Custom`** filters, search bar, **Preview / Knowledge Graph** inspector, and **Select Template**.

### 6. LaTeX Editor Workspace (`/editor`)

The core split-view workspace combining your parsed manuscript sidebar, a Monaco-based LaTeX IDE (plus TipTap/KaTeX visual mode), and live compiled PDF preview.

<p align="center">
  <img src="docs/assets/user-manual/06-latex-editor-workspace.jpg" alt="Section 6: Split-view LaTeX Editor showing template selection, AI Generate, Compile PDF, Monaco source editor, and live PDF preview" width="880" />
</p>

- **3-step generation flow:** **(1)** Select your **Journal Template**, **(2)** click **`AI Generate`** (or **`Fill Template`** for fast deterministic injection with zero AI wait), and **(3)** click **`Compile PDF`** once generation finishes.
- **Key controls:** **`Hide / Show Sources`** (toggles `Sections`/`Template`/`Sources`/`Drafts` sidebar), **`Fill Template`**, **`AI Generate`**, **`Code` / `Visual`** editor toggle, and **`Download .tex`**.

### 7. Compilation, Logs & the AI Assistant (`/editor`)

Compile, inspect errors, and request targeted AI edits—without leaving the Editor.

<p align="center">
  <img src="docs/assets/user-manual/07-compilation-and-ai-assistant.jpg" alt="Section 7: Compiler logs streaming step-by-step progress, Compile PDF button, and AI Chat Assistant toggle" width="880" />
</p>

- **What it does:** **Terminal – Compiler Log** streams step-by-step generation progress, validation checks, and raw LaTeX compiler output so you can pinpoint exact failing lines. **`AI Chat`** opens a context-aware copilot that understands your active template and source—supporting targeted edits (e.g., generating a 3-column table), compile-checked anchored diffs, and compiler-error explanations.
- **Key controls:** **`Compile PDF`**, **`Live preview`**, **`Saved`** sync status, **`AI Chat`** drawer toggle, and expandable **`Terminal – Compiler Log`**.

### 8. PDF Preview & Submission Export (`/preview`)

Final quality assurance, side-by-side comparison, and journal submission packaging.

<p align="center">
  <img src="docs/assets/user-manual/08-pdf-preview.jpg" alt="Section 8: PDF Preview workspace comparing Uploaded Draft side-by-side with AI Generated compiled PDF and Document Outline" width="880" />
</p>

- **What it does:** Compares the original **Uploaded Draft** side-by-side against the **AI Generated** compiled PDF, provides a clickable **Document Outline** and **Saved Papers** library, keeps previews synchronized (**`Sync: ON`**), and packages deliverables (**`PDF`**, `.tex`, `.bib`, and full **`ZIP`** bundle with figures). Workspace controls also include **Hide Library**, **Compare Versions**, **Publication Readiness**, and **Simulate Peer Review**.
- **Key controls:** **Prev / Next** page navigation, **Zoom Out / Zoom In / Fit to Page**, **`Download PDF`**, and **`Download ZIP`**.

### 9. CrossRef Integration & Citation Styles

Standardize references and switch citation formats directly inside the Editor using **CrossRef DOI lookup** and **CSL (`citeproc-py`)**.

<p align="center">
  <img src="docs/assets/user-manual/09-crossref-and-citation-styles.jpg" alt="Section 9: Citation style dropdown supporting 12 curated CSL styles including IEEE, APA 7th, Nature, ACM, Springer, Elsevier, ACS, and AMA" width="880" />
</p>

- **What it does:** Supports **12 curated citation styles** (**IEEE**, **APA 7th Edition**, **Nature**, **ACM**, **MLA**, **Chicago (Author-Date)**, **Springer (Author-Date)**, **Springer (Vancouver/Numeric)**, **IOP (Numeric)**, **Elsevier (Harvard)**, **ACS**, and **AMA**), one-click **`Restyle`** without regenerating the full document, and CrossRef metadata enrichment for embedded DOIs.
- **Tip:** Pick your desired citation style **before** clicking `AI Generate`—or switch anytime using the dropdown + **`Restyle`**. Always verify DOI-less references before submission.

### 10. Global Settings (`/settings`)

Configure workspace appearance, default author profile metadata, and local compiler behavior.

<p align="center">
  <img src="docs/assets/user-manual/10-global-settings.jpg" alt="Section 10: Global Settings overview covering theme toggle, default author profile, and compiler configuration" width="880" />
</p>

- **What it does:** Toggles **Light / Dark Mode**, stores a default **Author Profile** (name, affiliation, email), and configures the LaTeX engine (`pdflatex` for standard speed, `xelatex` for Unicode/system fonts—matching `tectonic`'s engine—or `lualatex` for heavy-memory documents).
- **Config note:** Engine preference can also be controlled via `LATEX_ENGINE` (`auto`, `texlive`, `tectonic`, `xelatex`, or `pdflatex`) in `backend/.env` (see [Configuration](#configuration)).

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

