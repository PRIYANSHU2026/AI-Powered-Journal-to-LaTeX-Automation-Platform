import fitz
import traceback
from app.services import document_parser

try:
    document_parser.parse_pdf_to_ir("/Users/priyanshutiwari/.gemini/antigravity-ide/brain/8edbc2c2-e90e-4036-8f4f-a4d6f6ed2c6f/.user_uploaded/media_1787277566837.pdf")
except Exception as e:
    traceback.print_exc()
