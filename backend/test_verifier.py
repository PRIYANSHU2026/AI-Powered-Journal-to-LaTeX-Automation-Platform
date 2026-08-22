import unittest
from app.models.document_ir import DocumentIR, FigureElement, TransformationPlan, ElementMapping
from app.ai.reasoning_verifier import ReasoningVerifier

class TestVerifier(unittest.TestCase):
    def test_verify_plan_missing(self):
        ir = DocumentIR(id="doc1")
        ir.figures.append(FigureElement(id="fig1", order=1))
        ir.figures.append(FigureElement(id="fig2", order=2))
        
        # Plan only maps fig1
        plan = TransformationPlan(
            mappings=[ElementMapping(source_element="fig1", target_environment="figure")]
        )
        
        is_valid = ReasoningVerifier.verify_plan(ir, plan)
        self.assertFalse(is_valid)
        self.assertEqual(plan.source_coverage, 0.5)
        
    def test_verify_plan_success(self):
        ir = DocumentIR(id="doc1")
        ir.figures.append(FigureElement(id="fig1", order=1))
        
        plan = TransformationPlan(
            mappings=[ElementMapping(source_element="fig1", target_environment="figure")]
        )
        
        is_valid = ReasoningVerifier.verify_plan(ir, plan)
        self.assertTrue(is_valid)
        self.assertEqual(plan.source_coverage, 1.0)

if __name__ == '__main__':
    unittest.main()
