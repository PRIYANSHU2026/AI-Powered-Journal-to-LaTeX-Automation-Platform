import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.getcwd(), 'backend')))
from app.models.document_ir import DocumentIR, AuthorElement

ir = DocumentIR(source_filename="test", source_type="pdf")
ir.authors.append(AuthorElement(id="1", content="John Doe", subtype="name", order=1))
ir.authors.append(AuthorElement(id="2", content="MIT", subtype="affiliation", order=2))

d = ir.to_classified_dict()
print(d["sections"])
