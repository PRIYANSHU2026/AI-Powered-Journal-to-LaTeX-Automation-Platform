"""Ollama-powered AI Classifier for document structure.

Classifies extracted text blocks into detailed academic components.
"""

import logging
import json
from app.ai.ollama_provider import OllamaProvider

logger = logging.getLogger(__name__)

class AIClassifier:
    def __init__(self):
        self.provider = OllamaProvider()
        
    async def classify_blocks(self, blocks: list[dict], model_name: str | None = None) -> list[dict]:
        """Classify a list of extracted blocks using Ollama."""
        
        # We need to map blocks to a format Ollama can read
        block_text = ""
        for i, b in enumerate(blocks):
            block_text += f"[BLOCK {i}]\n{b.get('text', '').strip()}\n\n"
            
        system_prompt = """You are an expert academic document classifier acting as a Strict Preservation Engine.
Your task is to analyze the provided extracted text blocks and classify EACH block into one of the following exact categories:

Title
Author
Affiliation
Email
ORCID
Abstract
Keywords
Section
Subsection
Paragraph
Figure Caption
Table Caption
Equation
Algorithm
Code Block
Reference
Footnote
Acknowledgement

CRITICAL REQUIREMENT: YOU MUST PRESERVE 100% OF THE ORIGINAL TEXT.
Do not rewrite, summarize, hallucinate, omit, or modify a single word of the "content" field. The "content" you output MUST be a 1:1 exact byte match of the input text block you are classifying. Your only job is to assign the correct classification label.

Output your response ONLY as a valid JSON array of objects.
Do not output any markdown formatting, only raw JSON.
Format:
[
  {
    "block_id": 0,
    "classification": "Title",
    "content": "..."
  },
  ...
]
"""

        try:
            # Send to Ollama
            response = await self.provider.generate(
                prompt=f"Classify these blocks:\n\n{block_text[:12000]}", # limit length to prevent context overflow
                system_prompt=system_prompt,
                temperature=0.1, # low temp for JSON consistency
                model_name=model_name
            )
            
            # Clean up response (sometimes Ollama wraps in ```json)
            clean_response = response.strip()
            if clean_response.startswith("```json"):
                clean_response = clean_response[7:]
            if clean_response.endswith("```"):
                clean_response = clean_response[:-3]
                
            classified_json = json.loads(clean_response)
            return classified_json
            
        except Exception as e:
            logger.error(f"AI Classification failed: {e}")
            raise

ai_classifier = AIClassifier()
