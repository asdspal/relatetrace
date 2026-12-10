"""docs/compatibility.md disclosure section is generated, never hand-synced."""
import subprocess


def test_disclosure_section_in_sync(tmp_path):
    with open("docs/compatibility.md") as fh:
        before = fh.read()
    subprocess.run(["python", "scripts/gen_compatibility.py"], check=True,
                   capture_output=True)
    with open("docs/compatibility.md") as fh:
        after = fh.read()
    assert before == after, "docs/compatibility.md drifted from adapter disclosure tables"


def test_disclosure_tables_present():
    with open("docs/compatibility.md") as fh:
        doc = fh.read()
    assert "### `otlp_openinference`" in doc
    assert "### `native`" in doc
    assert "| traceId |" in doc
    assert "no |" in doc  # lossy rows disclosed, not hidden
