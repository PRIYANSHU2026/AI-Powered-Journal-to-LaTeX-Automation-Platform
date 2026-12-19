# Contributing to AutoLaTeX

Thank you for your interest in contributing to the **AI-Powered Journal-to-LaTeX Automation Platform (AutoLaTeX)**! Whether you are fixing a parser bug, adding a journal template, improving documentation, or preparing a **Google Summer of Code (GSoC) / INCF** proposal, your contributions are welcome.

Please also read our **[AI Policy](AI_POLICY.md)** before submitting pull requests or proposals.

---

## Table of Contents

- [Code of Conduct](#code-of-conduct)
- [Ways to Contribute](#ways-to-contribute)
- [Development Setup](#development-setup)
- [Repository Conventions](#repository-conventions)
- [Testing & Quality Checks](#testing--quality-checks)
- [Submitting a Pull Request](#submitting-a-pull-request)
- [Reporting Bugs & Requesting Features](#reporting-bugs--requesting-features)
- [Common Contributor Tasks](#common-contributor-tasks)
- [Guidance for GSoC & First-Time Contributors](#guidance-for-gsoc--first-time-contributors)
- [License for Contributions](#license-for-contributions)

---

## Code of Conduct

We are committed to a welcoming, respectful, and inclusive open-science community:

- Treat fellow contributors, maintainers, and researchers with respect and patience.
- Give constructive, specific feedback focused on code, reproducibility, and user impact—never the person.
- Avoid spam, harassment, plagiarism, or unreviewed mass-generated submissions.
- Welcome newcomers who are learning FastAPI, React, LaTeX, or document parsing.

---

## Ways to Contribute

- **Bug fixes:** Extraction errors, broken LaTeX escaping, template mapping regressions, compilation issues, or UI bugs.
- **Structural improvements:** Modularizing large files, replacing ephemeral `id(dict)` label fallbacks, unifying shared PDF/DOCX parsing rules, implementing `ConstraintEngine`, or adding Celery worker tasks.
- **Journal templates:** Adding and compile-testing open-science, neuroscience, and STEM publisher templates (e.g., bioRxiv, Frontiers, eLife, PLOS, JOSS).
- **Tests & benchmarks:** Expanding `backend/tests/` or contributing permissively licensed sample manuscripts for fidelity testing.
- **Documentation:** Improving setup guides, API docs, architecture notes, and troubleshooting steps.

---

## Development Setup

1. **Fork and clone** the repository:
   ```bash
   git clone https://github.com/<your-username>/AI-Powered-Journal-to-LaTeX-Automation-Platform.git
   cd AI-Powered-Journal-to-LaTeX-Automation-Platform
   ```

2. **Create a feature branch** from the active development branch:
   ```bash
   git checkout -b fix/short-descriptive-name
   ```

3. **Configure environment variables:**
   ```bash
   cp .env.example backend/.env
   ```
   Update `SECRET_KEY` and `LLM_PROVIDER` (`ollama` is recommended for local development).

4. **Install dependencies:**
   ```bash
   # Backend (Python 3.11+)
   cd backend
   python -m venv .venv
   source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -r requirements.txt

   # Frontend (Node.js 18+)
   cd ../frontend
   npm install
   ```

5. **Run dev servers:**
   ```bash
   make backend    # FastAPI on http://localhost:8000 (docs at /docs)
   make frontend   # Vite dev server on http://localhost:5173
   ```

> **Tip:** You do not need an OpenAI or Gemini API key to contribute. Most parser, `TemplateAST`, `DocumentIR`, citation, and test workflows run completely offline (with optional local Ollama / Tectonic).

---

## Repository Conventions

### Branch Naming
Use short, descriptive prefixes:
- `feat/...` — new features or journal templates
- `fix/...` — bug fixes
- `refactor/...` — code restructuring without behavior change
- `test/...` — adding or improving tests
- `docs/...` — documentation updates

### Commit Messages
Write clear, imperative commit messages explaining *what* changed and *why*:
```text
fix(author-agent): use get_llm_provider instead of hardcoded OllamaProvider
feat(templates): add bioRxiv preprint template with compile test
test(validator): cover missing abstract and duplicate label checks
docs(readme): document tectonic vs texlive engine modes
```
Avoid vague commit messages such as `"commit"`, `"update"`, or `"fix stuff"`.

### Backend (Python / FastAPI)
- Follow `backend/pyproject.toml` Ruff rules (`E`, `F`, `I`, `N`, `W`, max line length `100`, target `py311`).
- **Preserve content fidelity:** Never introduce changes that silently drop extracted sections, figures, tables, equations, authors, or references. When uncertain, fall back safely and emit a clear warning or placeholder.
- **Keep `DocumentIR` and `TemplateAST` clean:** Source structure (heading hierarchy/nesting) and semantic classification are separate concerns—do not flatten or rename author headings purely for categorization.
- **Use the provider abstraction:** Obtain LLMs via `get_llm_provider()` rather than instantiating a specific provider (`OllamaProvider`, `OpenAIProvider`, `GeminiProvider`) directly.
- **No secrets or local artifacts:** Never commit `.env`, API keys, SQLite `.db` files, user PDFs, or temporary debug scripts.

### Frontend (React / Vite)
- Follow existing ESLint rules (`frontend/eslint.config.js`).
- Keep UI components responsive, accessible, and consistent with CSS theme variables (`--surface-*`, `--text-*`).
- Handle loading, empty, and error states gracefully—especially around long-running parsing, generation, and compilation endpoints.

---

## Testing & Quality Checks

Before opening a pull request, run the relevant checks:

```bash
# Backend unit tests
cd backend && pytest -v tests/

# Backend linting
cd backend && ruff check app/

# Frontend linting & production build check
cd frontend && npm run lint && npm run build
```

When changing extraction, generation, or LaTeX compilation logic:
- Add focused regression tests under `backend/tests/`.
- Keep tests deterministic and **do not require live external APIs or paid keys** (mock LLM and CrossRef calls).
- If you rely on a local TeX binary in a test, mark or skip gracefully when `tectonic`/`pdflatex`/`xelatex` is unavailable.

---

## Submitting a Pull Request

### PR Checklist
- [ ] PR focuses on **one logical change** (small, reviewable diffs are merged faster).
- [ ] Issue linked (if applicable), with a clear explanation of the **problem**, **root cause**, and **fix**.
- [ ] Relevant tests added or updated, and `pytest` passes locally.
- [ ] `ruff check app/` (backend) and `npm run lint` (frontend) pass without new errors.
- [ ] No unintended changes to unrelated files, debug scripts, `.db` files, or secrets.
- [ ] **AI usage disclosed** (if you used AI coding tools — see [`AI_POLICY.md`](AI_POLICY.md)).
- [ ] UI changes include screenshots or a short screen recording.
- [ ] Generated LaTeX changes were checked against content-fidelity expectations and compilation (when applicable).

---

## Reporting Bugs & Requesting Features

When opening an issue, please include:
1. **Environment:** OS, Python version, Node version, `LATEX_ENGINE` (`tectonic` / `texlive`), `LLM_PROVIDER` & model name.
2. **Steps to reproduce** (minimal `.pdf`/`.docx`/`.tex` snippet if permissible to share publicly—remove any private or unpublished research data).
3. **Expected vs. actual behavior.**
4. **Relevant logs** (backend stack trace, LaTeX `.log` error snippet, or browser console errors).

For **feature requests**, explain the researcher workflow problem first before jumping to implementation details.

---

## Common Contributor Tasks

### Adding a New Journal Template
1. Add a config module in `backend/app/journal_templates/<name>.py` defining `name`, `journal_type`, `publisher`, `documentclass`, `description`, `packages`, `citation_style`, `bibliography_style`, `page_layout`, and `template_code`.
2. Verify any bundled `.cls`/`.bst` assets under `backend/app/journal_templates/assets/<name>/` are **redistributable under a compatible license**, and note upstream licenses if required.
3. Register the config in `_seed_templates()` inside `backend/app/main.py`.
4. Add a test verifying `TemplateAST.parse(...)`, template filling, and clean LaTeX structure.

### Adding a New LLM Provider or Formatting Agent
- Implement the `LLMProvider` interface in `backend/app/ai/` and wire it into `get_llm_provider()` in `backend/app/ai/pipeline.py` and `model_router.py`.
- For new formatting agents under `backend/app/agents/`, ensure deterministic escaping of LaTeX special characters (`%`, `$`, `_`, `#`, `&`), stable unique `\label{}` generation, and safe fallbacks on malformed input.

---

## Guidance for GSoC & First-Time Contributors

- Start by running the project locally and exploring `backend/tests/` and `README.md`.
- Pick a small, well-scoped issue (fixing a bug, writing missing tests, or cleaning up a single module) before proposing a large architectural change.
- Ask questions clearly on issues with what you already tried and what you observed.
- All proposals and code submissions must reflect **your own understanding**—see [`AI_POLICY.md`](AI_POLICY.md) for full expectations on AI-assisted contributions.

---

## License for Contributions

By submitting a pull request, you agree that your contributions will be licensed under the same **[MIT License](LICENSE)** that covers this project. If you include third-party code, fonts, or LaTeX templates, you must confirm their license permits redistribution and document attribution clearly.

