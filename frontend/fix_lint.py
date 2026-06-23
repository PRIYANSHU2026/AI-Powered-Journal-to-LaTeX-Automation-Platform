import re

# 1. LatexEditorPage: Add CheckIcon import
with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/LatexEditorPage.jsx', 'r') as f:
    content = f.read()

if "import CheckIcon" not in content:
    content = content.replace("import CodeIcon from '@mui/icons-material/Code';", "import CodeIcon from '@mui/icons-material/Code';\nimport CheckIcon from '@mui/icons-material/Check';")

with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/LatexEditorPage.jsx', 'w') as f:
    f.write(content)

# 2. UploadCenter: Move useEffect down
with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/UploadCenter.jsx', 'r') as f:
    content = f.read()

use_effect = """  useEffect(() => {
    loadRecentProjects();
  }, []);
"""

if use_effect in content:
    content = content.replace(use_effect, "")
    
    # insert it after loadRecentProjects
    target = """  const loadRecentProjects = async () => {
    try {
      const res = await projectsAPI.list(0, 10);
      setRecentProjects(res.data);
    } catch (err) {
      console.error('Failed to load recent projects:', err);
    }
  };"""
    
    new_target = target + "\n\n" + use_effect
    content = content.replace(target, new_target)

with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/UploadCenter.jsx', 'w') as f:
    f.write(content)

# 3. ReviewClassification: Move useEffect down
with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/ReviewClassification.jsx', 'r') as f:
    content = f.read()

use_effect_review = """  useEffect(() => {
    if (!projectId) return;
    runClassification();
    detectModels();
  }, [projectId]);"""

if use_effect_review in content:
    content = content.replace(use_effect_review, "")
    target_review = """  const runClassification = async () => {
    setLoading(true);
    try {
      const res = await latexAPI.classify(projectId);
      if (res.data.classified) {
        setClassified(res.data.classified);
      }
    } catch (err) {
      console.error('Classification failed:', err);
      toast.error('AI Classification failed');
    } finally {
      setLoading(false);
    }
  };"""
    new_target_review = target_review + "\n\n" + use_effect_review
    content = content.replace(target_review, new_target_review)

with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/ReviewClassification.jsx', 'w') as f:
    f.write(content)

