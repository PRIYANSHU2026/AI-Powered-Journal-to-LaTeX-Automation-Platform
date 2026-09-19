"""Author Agent — Extracts and formats author blocks using AI for high fidelity."""

import json
import logging
import re
from app.ai.ollama_provider import OllamaProvider

logger = logging.getLogger(__name__)

class AuthorAgent:
    def __init__(self):
        self.provider = OllamaProvider()

    async def extract_authors(self, raw_author_text: str) -> list[dict]:
        """Extract structured author metadata using Ollama."""
        if not raw_author_text or len(raw_author_text) < 5:
            return []
            
        system_prompt = """You are an academic parser. Extract the authors, their affiliations, emails, and ORCIDs from the text.
Output a JSON array of objects. Do not output anything else.
Format:
[
  {
    "name": "Full Name",
    "affiliation": "University/Department Name",
    "email": "email@domain.com",
    "orcid": "0000-0000-0000-0000",
    "is_corresponding": true/false
  }
]"""

        try:
            response = await self.provider.generate(
                prompt=f"Extract authors from this text:\n\n{raw_author_text}",
                system_prompt=system_prompt,
                temperature=0.1
            )
            
            clean_response = response.strip()
            if clean_response.startswith("```json"):
                clean_response = clean_response[7:]
            if clean_response.endswith("```"):
                clean_response = clean_response[:-3]
                
            authors = json.loads(clean_response)
            return authors
        except Exception as e:
            logger.error(f"Author extraction failed: {e}")
            return []

    def format_ieee(self, authors: list[dict]) -> str:
        """Format structured authors into IEEE LaTeX block."""
        if not authors:
            return "\\IEEEauthorblockN{Author Name}"
            
        blocks = []
        for a in authors:
            name = a.get("name", "Unknown Author")
            affil = a.get("affiliation", "")
            email = a.get("email", "")
            orcid = a.get("orcid", "")
            
            block = f"\\IEEEauthorblockN{{{self._escape(name)}}}"
            
            if affil:
                block += f"\n\\IEEEauthorblockA{{\\textit{{{self._escape(affil)}}}}}"
            if email:
                block += f"\n\\IEEEauthorblockA{{{self._escape(email)}}}"
            if orcid:
                block += f"\n\\IEEEauthorblockA{{ORCID: {self._escape(orcid)}}}"
                
            blocks.append(block)
            
        return "\n\\and\n".join(blocks)
        
    def format_springer(self, authors: list[dict]) -> str:
        """Format structured authors into Springer sn-jnl LaTeX block."""
        if not authors:
            return "\\author{Unknown Author}"
            
        unique_affils = []
        author_blocks = []
        affil_blocks = []
        
        for a in authors:
            affil = a.get("affiliation", "")
            if affil and affil not in unique_affils:
                unique_affils.append(affil)
                
        for i, a in enumerate(authors):
            name = self._escape(a.get("name", "Unknown Author"))
            affil = a.get("affiliation", "")
            email = self._escape(a.get("email", ""))
            is_corr = a.get("is_corresponding", False)
            
            # Use * for first author if no explicit corresponding author is found
            if i == 0 and not any(x.get("is_corresponding") for x in authors):
                is_corr = True
                
            cmd = "\\author*" if is_corr else "\\author"
            
            if affil:
                idx = unique_affils.index(affil) + 1
                author_str = f"{cmd}[{idx}]{{{name}}}"
            else:
                author_str = f"{cmd}{{{name}}}"
                
            if email:
                author_str += f"\\email{{{email}}}"
                
            author_blocks.append(author_str)
            
        for i, affil in enumerate(unique_affils):
            idx = i + 1
            cmd = "\\affil*" if idx == 1 else "\\affil"
            safe_affil = self._escape(affil)
            affil_blocks.append(f"{cmd}[{idx}]{{{safe_affil}}}")
            
        return "\n".join(author_blocks) + "\n\n" + "\n".join(affil_blocks)
        
    def format_acm(self, authors: list[dict]) -> str:
        """Format structured authors into ACM acmart blocks.

        acmart requires exactly ONE author per \\author macro. Handing it a
        comma-joined list (what the generic fallback produced) raises
        "Class acmart Warning: Do not put several authors in the same
        \\author macro!" and leaves the class's author machinery iterating
        over a malformed list -- which is what turns into the runaway
        "File ended while scanning use of \\next" further down the compile.

        Each author's \\orcid / \\affiliation / \\email must follow its own
        \\author, and the institution belongs inside \\affiliation.
        """
        if not authors:
            return "\\author{Unknown Author}\n\\affiliation{%\n  \\institution{Unknown}\n}"

        blocks = []
        for a in authors:
            name = self._escape(a.get("name", "")) or "Unknown Author"
            affil = self._escape(a.get("affiliation", ""))
            email = self._escape(a.get("email", ""))
            orcid = self._escape(a.get("orcid", ""))

            block = [f"\\author{{{name}}}"]
            if orcid:
                block.append(f"\\orcid{{{orcid}}}")

            # acmart hard-errors with "No country present for an affiliation"
            # unless \country is given. Extracted affiliations are normally
            # "<institution>, <city>, <country>", so take the trailing
            # segment rather than inventing a country -- an empty \country{}
            # satisfies the class without asserting anything false.
            parts = [p.strip() for p in affil.split(",") if p.strip()]
            if len(parts) >= 2:
                institution, country = ", ".join(parts[:-1]), parts[-1]
            else:
                institution, country = (affil or "Unaffiliated"), ""
            block.append(
                "\\affiliation{%\n"
                f"  \\institution{{{institution}}}\n"
                f"  \\country{{{country}}}\n"
                "}"
            )
            if email:
                block.append(f"\\email{{{email}}}")
            blocks.append("\n".join(block))

        return "\n\n".join(blocks)

    # Single-pass, so a replacement's own backslash/braces are never
    # re-escaped by a later rule in the same call.
    _ESCAPES = {
        "\\": "\\textbackslash{}",
        "&": "\\&", "%": "\\%", "$": "\\$", "#": "\\#", "_": "\\_",
        "{": "\\{", "}": "\\}",
        "~": "\\textasciitilde{}", "^": "\\textasciicircum{}",
    }
    _ESCAPE_RE = re.compile(r"[\\&%$#_{}~^]")

    def _escape(self, text: str) -> str:
        """Make extracted author text safe inside a LaTeX command argument.

        Braces were NOT escaped here, and these values come from an LLM
        parsing messy PDF-extracted author lines -- so a single stray '}' in
        an affiliation went straight into the preamble. Two distinct real
        failures, same cause: on IEEEtran it printed as a literal '}' at the
        end of the author block, and on a template whose preamble opens a
        group across several lines (Revista's \\chead[C]{...}) it closed that
        group early, which then made the template's OWN closing brace look
        stray -- it was escaped to '\\}', leaving \\chead permanently open and
        the document unable to reach \\begin{document} at all.

        A person's name, institution, email or ORCID never legitimately
        contains LaTeX markup, so escaping all of it is lossless here.
        """
        if not text:
            return ""
        return self._ESCAPE_RE.sub(lambda m: self._ESCAPES[m.group(0)], text)

author_agent = AuthorAgent()
