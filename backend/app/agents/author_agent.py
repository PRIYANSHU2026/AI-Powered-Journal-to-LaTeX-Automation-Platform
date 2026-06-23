"""Author Agent — Extracts and formats author blocks using AI for high fidelity."""

import json
import logging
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
        
    def _escape(self, text: str) -> str:
        if not text:
            return ""
        return text.replace("&", "\\&").replace("%", "\\%").replace("$", "\\$").replace("#", "\\#").replace("_", "\\_")

author_agent = AuthorAgent()
