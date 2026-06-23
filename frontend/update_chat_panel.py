import re

with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/components/AIChatPanel.jsx', 'r') as f:
    content = f.read()

# Add import
import_statement = "import Draggable from 'react-draggable';\n"
if "import Draggable" not in content:
    content = content.replace("import { useState, useRef, useEffect } from 'react';", "import { useState, useRef, useEffect } from 'react';\n" + import_statement)

# Modify return statement
old_return = """  return (
    <div
      style={{
        width: 380,
        display: 'flex',
        flexDirection: 'column',
        background: 'var(--surface-bg)',
        borderLeft: '1px solid var(--surface-border)',
        height: '100%',
      }}
    >
      {/* Header */}
      <div"""

new_return = """  return (
    <Draggable handle=".chat-drag-handle" bounds="parent">
    <div
      style={{
        width: 400,
        height: '80vh',
        display: 'flex',
        flexDirection: 'column',
        background: 'var(--surface-bg)',
        border: '1px solid var(--surface-border)',
        borderRadius: 'var(--radius-lg)',
        boxShadow: '0 10px 40px rgba(0,0,0,0.3)',
        position: 'absolute',
        top: 20,
        right: 20,
        zIndex: 1000,
        overflow: 'hidden'
      }}
    >
      {/* Header */}
      <div
        className="chat-drag-handle\""""

content = content.replace(old_return, new_return)

# Close Draggable at the end
content = content.replace("    </div>\n  );\n}\n", "    </div>\n    </Draggable>\n  );\n}\n")

with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/components/AIChatPanel.jsx', 'w') as f:
    f.write(content)

