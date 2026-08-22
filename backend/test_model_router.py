import unittest
from app.ai.model_router import model_router, PipelineMode

class TestModelRouter(unittest.TestCase):
    def test_manual_override(self):
        profile = model_router.detect_profile("llama3.2:1b")
        self.assertEqual(profile.recommended_pipeline, PipelineMode.LIGHTWEIGHT)
        
    def test_dynamic_reasoning(self):
        profile = model_router.detect_profile("deepseek-r1:7b")
        self.assertEqual(profile.recommended_pipeline, PipelineMode.REASONING)
        self.assertTrue(profile.reasoning_capable)
        
    def test_vision(self):
        profile = model_router.detect_profile("llava:13b")
        self.assertTrue(profile.vision_capable)
        self.assertEqual(profile.recommended_pipeline, PipelineMode.LIGHTWEIGHT)

if __name__ == '__main__':
    unittest.main()
