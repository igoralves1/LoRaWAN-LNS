#!/usr/bin/env bash
# Build every tutorial in DOCX and PDF.
# Formatting (Arial 12 pt, double spacing, justified body, page numbers) comes
# from reference.docx.
#
# Requirements: pandoc, LibreOffice (soffice)
#
#   ./docs/build/build-docs.sh            # build all
#   ./docs/build/build-docs.sh v2         # build only sources matching "v2"
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOCS="$(dirname "$HERE")"
FILTER="${1:-}"

# source markdown  ->  output basename
build() {
  local src="$1" name="$2"

  if [[ -n "$FILTER" && "$src" != *"$FILTER"* ]]; then
    return 0
  fi

  echo "==> $name"
  pandoc "$DOCS/$src" \
    --from=markdown \
    --reference-doc="$HERE/reference.docx" \
    --standalone \
    --output="$DOCS/$name.docx"

  soffice --headless --convert-to pdf --outdir "$DOCS" "$DOCS/$name.docx" >/dev/null
  echo "    $(ls -lh "$DOCS/$name.docx" | awk '{print $5}') docx   " \
       "$(ls -lh "$DOCS/$name.pdf" | awk '{print $5}') pdf"
}

build "tutorial-v1.md"    "LoRaWAN-Tutorial-V1"
build "tutorial-v2.md"    "LoRaWAN-Tutorial-V2"
build "tutorial-v2-pt.md" "LoRaWAN-Tutorial-V2-PT"

echo "Done."
