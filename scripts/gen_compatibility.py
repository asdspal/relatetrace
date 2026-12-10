"""Regenerate the adapter disclosure section of docs/compatibility.md.

The section between the GENERATED markers is produced from the adapters'
machine-readable disclosure tables - never hand-synced (specs.md S1.2).
"""
import sys

sys.path.insert(0, ".")
from relatetrace.adapters import ADAPTERS

PATH = "docs/compatibility.md"
BEGIN = "<!-- GENERATED adapter disclosure: scripts/gen_compatibility.py -->"
END = "<!-- /GENERATED -->"


def render():
    lines = [BEGIN, "", "## Adapter disclosure tables", "",
             "Generated from the adapters' machine-readable disclosure tables.",
             ""]
    for name in sorted(ADAPTERS):
        lines.append(f"### `{name}`")
        lines.append("")
        lines.append("| source field | canonical field | lossless | note |")
        lines.append("|---|---|---|---|")
        for row in ADAPTERS[name].disclosure():
            lines.append(
                f"| {row['source_field']} | {row['canonical_field']} | "
                f"{'yes' if row['lossless'] else 'no'} | {row.get('note', '')} |"
            )
        lines.append("")
    lines.append("The `otlp_openinference` adapter ingests real OTLP/JSON "
                 "(verified against an SDK-generated fixture, "
                 "`tests/fixtures/otlp/sdk_generated.otlp.json`). It emits no "
                 "claims or constraints: OTLP carries no such concept, so "
                 "claim-dependent motifs structurally cannot fire on pure OTLP input.")
    lines.append("")
    lines.append(END)
    return "\n".join(lines)


def main():
    with open(PATH) as fh:
        doc = fh.read()
    block = render()
    if BEGIN in doc and END in doc:
        doc = doc[:doc.index(BEGIN)] + block + doc[doc.index(END) + len(END):]
    else:
        doc = doc.rstrip() + "\n\n" + block + "\n"
    with open(PATH, "w") as fh:
        fh.write(doc)
    print("docs/compatibility.md regenerated")


if __name__ == "__main__":
    main()
