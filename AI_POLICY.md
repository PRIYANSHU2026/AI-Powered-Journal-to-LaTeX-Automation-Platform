# AI Policy

This policy governs **two distinct areas** of the **AI-Powered Journal-to-LaTeX Automation Platform (AutoLaTeX)**:

1. **AI Usage When Contributing** (pull requests, issues, documentation, tests, and GSoC proposals).
2. **Responsible AI Usage Inside the Platform** (how AutoLaTeX processes scientific manuscripts and protects research integrity and privacy).

---

## 1. Core Principles

- **Human accountability:** People—not AI models—are responsible for every line of code merged into this repository and every scientific claim exported from this platform.
- **Transparency:** Disclose meaningful AI assistance in both software contributions and academic manuscripts where required.
- **Content fidelity over fluency:** In scientific publishing, silently dropping an equation, altering a number, or inventing a citation is far worse than leaving a flagged placeholder.
- **Privacy by default:** Researchers should be able to process unpublished manuscripts locally without sending data to third-party cloud APIs.
- **Licensing & attribution:** Never introduce copyrighted, proprietary, or license-incompatible material generated or retrieved by AI tools.

---

## 2. Policy for Contributors Using AI Coding Tools

AI coding assistants (e.g., Copilot, Cursor, Claude, Gemini, ChatGPT, local LLMs) are **permitted as productivity aids**—they are **not** substitutes for engineering judgment, testing, or understanding the codebase.

### Allowed Uses
- Exploring unfamiliar code, explaining LaTeX/FastAPI/React concepts, or drafting test cases.
- Refactoring boilerplate, improving documentation clarity, or drafting initial implementations **that you thoroughly review, test, and understand**.
- Debugging compiler/parser errors or suggesting edge cases.

### Prohibited Uses
- **Blindly generated PRs ("AI slop"):** Opening pull requests with unreviewed, untested, or overly broad AI-generated diffs.
- **Unexplained code:** Submitting code whose logic, edge cases, or trade-offs you cannot explain during code review.
- **Fabricated results or citations:** Submitting invented test outputs, fake benchmarks, nonexistent APIs/imports, or hallucinated references.
- **Automated spam:** Sending mass AI-generated issues, comments, or reviews to inflate contribution counts.
- **Sharing sensitive data:** Pasting secrets, private API keys, credentials, or non-public user manuscripts into external AI services.

### Mandatory Disclosure in Pull Requests
If AI tools materially contributed to your PR (beyond trivial autocomplete), include a brief note in your PR description:

```markdown
### AI Assistance Disclosure
- **Tool(s) used:** <e.g., none / GitHub Copilot / ChatGPT / local Ollama>
- **Scope:** <e.g., drafted unit tests, suggested regex refactor, helped debug test failure>
- **Human verification:** <e.g., manually reviewed every line, ran pytest + ruff + manual PDF compile>
```

### Licensing & Ownership
Contributors must ensure that any AI-assisted code they submit does not reproduce verbatim third-party code under incompatible licenses (e.g., GPL-only snippets or proprietary publisher templates) and can be legitimately contributed under the repository's **[MIT License](LICENSE)**.

### Policy for GSoC / INCF Applicants
- Proposals should reflect **your own analysis** of the codebase, realistic milestones, and honest scoping.
- Mentors may ask follow-up technical questions about your PRs and proposal; you are expected to explain your design choices without relying on live AI prompting.
- Clear, modest, well-tested human-verified contributions are strongly preferred over large AI-generated rewrites.

---

## 3. How AutoLaTeX Uses AI Responsibly

AutoLaTeX is designed specifically to minimize classic LLM failure modes in scientific publishing:

### Structure-First, Not Freehand Rewriting
- Source documents are parsed into a canonical **`DocumentIR`** before AI touches formatting.
- Journal templates are parsed into a **`TemplateAST`** that **locks** structural regions (`\documentclass`, preambles, macros, custom environments) so AI models cannot arbitrarily corrupt publisher templates.

### Deterministic Safety Nets & Verification
- **Content-fidelity gate** (`backend/app/services/content_fidelity.py`): Checks extracted counts (sections, figures, tables, equations, authors, references) against generated LaTeX and falls back to deterministic template assembly if an LLM drops content.
- **Compile-checked edit proposals** (`backend/app/latex/verify.py`): Edits proposed by the ReAct AI assistant are anchored and compile-tested against a copy of the document before the user accepts the diff.
- **Human-in-the-loop review:** Users can inspect classification results (`ReviewClassification`), edit code/visual output directly, and approve or reject every AI-proposed diff.

### Citation Integrity
- AutoLaTeX prefers **verified bibliographic metadata** from CrossRef DOI lookups and deterministic CSL formatting (`citeproc-py`) over asking an LLM to synthesize reference strings from memory.
- Missing or unresolvable references fall back to the original extracted text rather than fabricated metadata.

### Local-First & Pluggable Providers
- **Default provider (`ollama`):** Runs inference locally on the user's machine so unpublished manuscripts do not leave the device.
- **Optional cloud providers (`openai`, `gemini`):** Enabled only when explicitly configured by the user with their own API keys.

---

## 4. Academic Integrity Notice for Researchers

Using AutoLaTeX does **not** transfer authorship or editorial responsibility to the tool:

- **Verify every scientific element:** Always review generated numbers, statistical symbols, equations, tables, figure captions, author affiliations/ORCIDs, and citations against your source manuscript before submission.
- **Check target journal policies:** Many journals and preprint servers (including IEEE, Elsevier, Springer Nature, ACM, Nature, Frontiers, and PLOS) have specific rules requiring disclosure of AI-assisted formatting, rewriting, or editing. Follow the policy of your target venue.
- **Do not rely on AI for scientific claims:** AutoLaTeX is intended for manuscript structuring, LaTeX formatting, and editing assistance—not for fabricating data, results, figures, or citations.

---

## 5. Privacy & External Data Flows

| Feature | Data Location | Notes |
| --- | --- | --- |
| Document parsing & local storage | **Local** | Stored under `backend/storage/` and configured database (`sqlite` by default) |
| LaTeX compilation (`texlive`) | **Local** | Runs offline against local TeX packages |
| LaTeX compilation (`tectonic`) | **Local (fetches packages)** | Downloads missing TeX packages online on first use; manuscript text stays local |
| `LLM_PROVIDER=ollama` | **Local** | Inference runs on your local Ollama server |
| `LLM_PROVIDER=openai` / `gemini` | **External API** | Prompts/text sent to the provider you configured under their terms & privacy policy |
| CrossRef DOI lookup | **External API** | Sends extracted DOI strings only to `api.crossref.org` to fetch public bibliographic metadata |

Administrators deploying AutoLaTeX for labs or institutions should configure PostgreSQL, rotate `SECRET_KEY`, review data retention policies, and disable cloud LLM providers if handling confidential or embargoed manuscripts.

---

## 6. Enforcement & Updates

- Pull requests that repeatedly violate Section 2 (e.g., unreviewed spam or undisclosed broken AI code) may be closed without merge.
- Security or privacy issues involving AI prompts, data leakage, or untrusted LaTeX/template execution should be reported directly to the maintainers rather than posted with sensitive payloads publicly.
- This policy may evolve alongside new platform features, INCF/GSoC guidelines, and academic publishing standards. Updates will be proposed through standard pull requests.

