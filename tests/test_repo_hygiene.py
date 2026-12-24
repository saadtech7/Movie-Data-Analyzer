"""Guards against the repo problems we hit before: Windows line endings, broken README images."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = sorted(ROOT.glob("*.sh"))


@pytest.mark.parametrize("path", SCRIPTS + [ROOT / "Makefile"], ids=lambda p: p.name)
def test_no_windows_line_endings(path):
    assert b"\r" not in path.read_bytes(), f"{path.name} has CRLF line endings (breaks bash/make)"


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not installed")
@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_shell_scripts_have_valid_syntax(path):
    assert subprocess.run(["bash", "-n", str(path)], capture_output=True).returncode == 0


def test_makefile_recipes_use_tabs():
    for line in (ROOT / "Makefile").read_text().splitlines():
        if line and line[0] == " " and not line.strip().startswith("#"):
            pytest.fail(f"Makefile line starts with spaces instead of a tab: {line!r}")


def test_readme_images_exist():
    readme = (ROOT / "README.md").read_text()
    local = [m for m in re.findall(r'(?:src="|\]\()([^")\s]+\.(?:png|gif|jpg))', readme) if not m.startswith("http")]
    assert local, "README should show at least one chart"
    for rel in local:
        assert (ROOT / rel).exists(), f"README links to a missing image: {rel}"


def test_git_config_files_are_real_dotfiles():
    assert (ROOT / ".gitattributes").exists() and (ROOT / ".gitignore").exists()
    assert not (ROOT / "gitignore").exists() and not (ROOT / "gitattributes").exists()


def test_requirements_cover_what_the_code_imports():
    reqs = (ROOT / "requirements.txt").read_text().lower()
    for pkg in ("pandas", "matplotlib", "streamlit"):
        assert pkg in reqs
