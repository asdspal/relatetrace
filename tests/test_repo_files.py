from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_license_is_apache_2():
    text = (ROOT / "LICENSE").read_text()
    assert text.startswith("Apache License")
    assert "Version 2.0, January 2004" in text


def test_gitignore_protects_secrets_caches_and_release_files():
    lines = (ROOT / ".gitignore").read_text().splitlines()
    for required in [
        ".env",
        "*.auth-token",
        ".venv/",
        "__pycache__/",
        ".pytest_cache/",
        ".ruff_cache/",
        "relate-linux-amd64",
        "SHA256SUMS",
        "SHA256SUMS.sig",
        "allowed_signers",
    ]:
        assert required in lines


def test_operator_decisions_copy_exists():
    path = ROOT / "operator_decisions.md"
    assert path.exists()
    assert path.read_text().splitlines()[0] == "# Operator decisions"


def test_directory_skeleton_is_versioned():
    for directory in ["scripts", "fixtures", "relatetrace", "results", "store"]:
        assert (ROOT / directory / ".gitkeep").exists()
