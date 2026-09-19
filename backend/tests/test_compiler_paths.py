"""The local-engine (latexmk/pdflatex) path, which tectonic-only machines never run.

Every engine here executes with cwd=work_dir, so each argument must be
relative to work_dir -- not to the server's CWD. A project workspace is
passed in relative ("./storage/projects/<id>"), so getting this wrong makes
latexmk resolve the path a second time from inside itself and stop with
"Error in changing directory". Reported from a Windows TeX Live install;
invisible on any machine without latexmk.
"""

import os
import stat
import subprocess
import textwrap

import pytest

from app.latex.compiler import LatexCompiler


def _fake_engine(tmp_path, name):
    """An engine stub that fails unless every path it is given resolves
    from its OWN working directory, then emits a believable main.pdf."""
    script = tmp_path / name
    script.write_text(textwrap.dedent("""\
        #!/bin/sh
        outdir="."
        job=""
        for arg in "$@"; do
          case "$arg" in
            -outdir=*) outdir="${arg#-outdir=}" ;;
            -output-directory) shift ;;
            -*) ;;
            *) job="$arg" ;;
          esac
        done
        if [ ! -f "$job" ]; then
          echo "! stub: cannot find job '$job' from $(pwd)" >&2
          exit 2
        fi
        case "$job" in */*|*\\\\*)
          echo "! stub: job must be a basename, got '$job'" >&2
          exit 2 ;;
        esac
        printf '%%PDF-1.5\\n%%stub\\n' > "$outdir/main.pdf"
        echo "stub ok in $(pwd)"
    """))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


MINIMAL = "\\documentclass{article}\n\\begin{document}\nHi.\n\\end{document}\n"


@pytest.fixture
def relative_workspace(tmp_path, monkeypatch):
    """A workspace addressed RELATIVELY, exactly as project_workspace_dir does."""
    monkeypatch.chdir(tmp_path)
    rel = os.path.join(".", "storage", "projects", "abc-123")
    os.makedirs(rel, exist_ok=True)
    return rel


def test_latexmk_runs_against_a_relative_workspace(tmp_path, relative_workspace):
    compiler = LatexCompiler()
    compiler.engine_preference = "texlive"
    compiler.latexmk_cmd = _fake_engine(tmp_path, "latexmk_stub")
    compiler.local_engine_cmd = compiler.latexmk_cmd
    compiler.pdflatex_cmd = None
    result = compiler.compile(MINIMAL, None, relative_workspace, None, None, timeout=60)
    assert result["success"], result.get("log", "")[-600:]
    assert os.path.isfile(os.path.join(relative_workspace, "main.pdf"))


def test_local_engine_runs_against_a_relative_workspace(tmp_path, relative_workspace):
    compiler = LatexCompiler()
    compiler.engine_preference = "texlive"
    compiler.latexmk_cmd = None          # force the pdflatex/xelatex branch
    compiler.local_engine_cmd = _fake_engine(tmp_path, "engine_stub")
    compiler.pdflatex_cmd = compiler.local_engine_cmd
    compiler.bibtex_cmd = None
    result = compiler.compile(MINIMAL, None, relative_workspace, None, None, timeout=60)
    assert result["success"], result.get("log", "")[-600:]
    assert os.path.isfile(os.path.join(relative_workspace, "main.pdf"))


def test_workspace_is_absolutised(tmp_path, monkeypatch):
    """Downstream code joins onto work_dir; a relative one breaks under cwd changes."""
    monkeypatch.chdir(tmp_path)
    rel = os.path.join(".", "storage", "projects", "abc-123")
    os.makedirs(rel, exist_ok=True)
    compiler = LatexCompiler()
    compiler.engine_preference = "texlive"
    compiler.latexmk_cmd = _fake_engine(tmp_path, "latexmk_stub2")
    compiler.local_engine_cmd = compiler.latexmk_cmd
    result = compiler.compile(MINIMAL, None, rel, None, None, timeout=60)
    assert os.path.isabs(result["pdf_path"]), result["pdf_path"]


# --- batchmode hides errors in main.log --------------------------------------

def test_errors_are_read_from_main_log(tmp_path):
    """batchmode writes nothing useful to stdout; main.log has the real error."""
    (tmp_path / "main.log").write_text(
        "This is XeTeX, Version 3.141592653\n"
        "! LaTeX Error: File `foo.sty' not found.\n"
        "\n"
        "l.42 \\usepackage{foo}\n"
        "! Emergency stop.\n"
        "*** (job aborted)\n"
    )
    found = LatexCompiler._read_tex_log_errors(str(tmp_path))
    assert any("File `foo.sty' not found" in e for e in found)
    assert any("l.42" in e for e in found), "source line not paired with the error"
    assert any("Emergency stop" in e for e in found)


def test_missing_main_log_is_not_an_error(tmp_path):
    assert LatexCompiler._read_tex_log_errors(str(tmp_path)) == []


def test_local_engine_failure_falls_back_to_tectonic(tmp_path, monkeypatch):
    """A local toolchain that trips must not sink the compile when tectonic
    can build the same source."""
    monkeypatch.chdir(tmp_path)
    ws = os.path.join(".", "storage", "projects", "fb-1")
    os.makedirs(ws, exist_ok=True)

    broken = tmp_path / "broken_engine"
    broken.write_text("#!/bin/sh\necho 'boom' >&2\nexit 1\n")
    broken.chmod(broken.stat().st_mode | stat.S_IEXEC)

    compiler = LatexCompiler()
    compiler.engine_preference = "texlive"
    compiler.latexmk_cmd = None
    compiler.local_engine_cmd = str(broken)
    compiler.pdflatex_cmd = str(broken)
    if not compiler._find_command("tectonic"):
        pytest.skip("tectonic not installed")

    result = compiler.compile(MINIMAL, None, ws, None, None, timeout=180)
    assert result["success"], result.get("errors")
    assert "recovered with tectonic" in (result.get("log") or "")
