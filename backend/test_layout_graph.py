import unittest
from app.models.document_ir import DocumentIR, ParagraphElement, SectionElement, FigureElement, AuthorElement
from app.services.layout_graph_builder import build_layout_graph

class TestLayoutGraph(unittest.TestCase):
    def test_graph_building(self):
        ir = DocumentIR(id="test_doc", title="Test Graph")
        ir.authors.append(AuthorElement(id="auth_1", content="Alice", order=1))
        ir.sections.append(SectionElement(id="sec_1", heading="Intro", order=2))
        ir.paragraphs.append(ParagraphElement(id="para_1", content="Hello", order=3))
        ir.figures.append(FigureElement(id="fig_1", caption="A figure", order=4))
        
        ir = build_layout_graph(ir)
        
        # Verify sequence
        elements = ir.authors + ir.sections + ir.paragraphs + ir.figures
        elements.sort(key=lambda x: x.order)
        
        self.assertEqual(elements[0].next_element, "sec_1")
        self.assertEqual(elements[1].previous_element, "auth_1")
        self.assertEqual(elements[1].next_element, "para_1")
        self.assertEqual(elements[2].next_element, "fig_1")
        self.assertEqual(elements[3].previous_element, "para_1")
        
if __name__ == '__main__':
    unittest.main()
