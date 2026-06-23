"""Test configuration and fixtures."""

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from app.main import app


@pytest_asyncio.fixture
async def client():
    """Create an async test client."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def sample_latex():
    """Sample LaTeX content for testing."""
    return r"""\documentclass[conference]{IEEEtran}
\usepackage{graphicx}
\usepackage{amsmath}

\title{Test Paper}
\author{Test Author}

\begin{document}
\maketitle

\begin{abstract}
This is a test abstract.
\end{abstract}

\section{Introduction}
This is the introduction.

\section{Conclusion}
This is the conclusion.

\end{document}
"""
