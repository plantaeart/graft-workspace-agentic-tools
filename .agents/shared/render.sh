#!/usr/bin/env bash
# ---
# name: render
# description: "Render a .pptx/.docx/.xlsx/.odp/.odt/.ods (or template) to PNG: <out-dir>/<unit>-NN.png (unit = slide | page | sheet)."
# ---
# Usage: render.sh file out-dir [width-px]
# RENDERER=auto (default) | com | libreoffice
#   com        : the real Office application through COM from WSL (reference rendering: true fonts and layout)
#   libreoffice: soffice -> PDF -> pdftoppm; from the flake's `render` shell when soffice is not on PATH.
#                Fonts may be substituted: text fit is approximate.
#
# Per-format code lives in render.d/<fmt>.sh and defines:
#   UNIT=slide|page|sheet        prefix of the PNG names
#   COM_APP=Word.Application     COM class probed by has_com
#   render_com                   writes $out/$UNIT-NN.png using com_begin / ps / com_end
# Helpers available to render.d files: has_com, ps, com_begin, com_end, pdf_to_pngs.
set -euo pipefail

here=$(dirname "$(realpath "$0")")
file=$(realpath "$1")
out=$(realpath -m "$2")
width=${3:-1600}
renderer=${RENDERER:-auto}
root=${WORKSPACE_ROOT:-$(realpath "$here/../..")}

[[ -f $file ]] || { echo "render: no such file: $file" >&2; exit 2; }
ext=${file##*.}
ext=${ext,,}
case $ext in
  pptx | potx) fmt=pptx ;;
  docx | dotx) fmt=docx ;;
  xlsx | xltx) fmt=xlsx ;;
  odp | otp) fmt=odp ;;
  odt | ott) fmt=odt ;;
  ods | ots) fmt=ods ;;
  *) echo "render: unsupported file type .$ext (pptx, docx, xlsx, odp, odt, ods)" >&2; exit 2 ;;
esac
[[ -f $here/render.d/$fmt.sh ]] || { echo "render: no renderer for $fmt yet ($here/render.d/$fmt.sh)" >&2; exit 2; }
# shellcheck source=/dev/null
source "$here/render.d/$fmt.sh"

# ps SCRIPT: run PowerShell (UTF-8 output, CRs stripped); on failure print its first error lines. In SCRIPT escape the
# shell's own dollar signs as \$. WSL interop sometimes times out after ~10 s ("accept4 failed 110") before the script
# even starts, in bursts: the same call works when repeated, so retry up to 6 times.
ps() {
  local err out rc n
  err=$(mktemp)
  for n in 1 2 3 4 5 6; do
    rc=0
    out=$(powershell.exe -NoProfile -Command "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $1" 2>"$err") || rc=$?
    grep -q 'accept4 failed' "$err" || break
    sleep 1
  done
  printf '%s\n' "$out" | tr -d '\r'
  ((rc == 0)) || { head -n 3 "$err" | tr -d '\r' >&2; echo "render: PowerShell failed (exit $rc)" >&2; }
  rm -f "$err"
  return "$rc"
}

has_com() { [[ -n $COM_APP ]] && command -v powershell.exe >/dev/null 2>&1 && [[ $(ps "try { \$a = New-Object -ComObject $COM_APP; \$a.Quit(); 'yes' } catch { 'no' }") == yes ]]; }

# com_begin: Office cannot always open \\wsl.localhost paths, so work in the Windows temp folder.
# Sets tmp_win / tmp_lin (the same folder), copies the document there as doc.<ext>, removes the folder on exit.
com_begin() {
  local wtemp
  wtemp=$(ps '$env:TEMP')
  tmp_win="$wtemp\\office-render-$$"
  tmp_lin=$(wslpath -u "$tmp_win")
  mkdir -p "$tmp_lin"
  trap 'rm -rf "$tmp_lin"' EXIT
  cp "$file" "$tmp_lin/doc.$ext"
}

# com_end: move the PNGs written to tmp_lin into out-dir.
com_end() {
  mv "$tmp_lin"/"$UNIT"-*.png "$out"/
}

# pdf_to_pngs file.pdf: PNG per page as <out>/<unit>-NN.png (pdftoppm pads to the page count's width: normalise to 2).
pdf_to_pngs() {
  local tmp f n
  tmp=$(mktemp -d)
  if command -v pdftoppm >/dev/null; then
    pdftoppm -png -scale-to-x "$width" -scale-to-y -1 "$1" "$tmp/$UNIT"
  else
    nix develop "$root#render" --command pdftoppm -png -scale-to-x "$width" -scale-to-y -1 "$1" "$tmp/$UNIT"
  fi
  for f in "$tmp/$UNIT"-*.png; do
    n=$(basename "$f" .png)
    n=$((10#${n#"$UNIT"-}))
    mv "$f" "$(printf '%s/%s-%02d.png' "$out" "$UNIT" "$n")"
  done
  rm -rf "$tmp"
}

render_libreoffice() {
  local tmp
  tmp=$(mktemp -d)
  # own profile dir: parallel renders (and a running LibreOffice) would otherwise lock each other out
  local lo=(--headless "-env:UserInstallation=file://$tmp/profile" --convert-to pdf --outdir "$tmp" "$file")
  if command -v soffice >/dev/null; then
    soffice "${lo[@]}" >/dev/null
  else
    nix develop "$root#render" --command soffice "${lo[@]}" >/dev/null
  fi
  pdf_to_pngs "$tmp"/*.pdf
  rm -rf "$tmp"
}

mkdir -p "$out"
rm -f "$out/$UNIT"-*.png

case $renderer in
  com) render_com ;;
  libreoffice) render_libreoffice ;;
  auto)
    if has_com; then
      render_com
    else
      [[ -z $COM_APP ]] || echo "render: $COM_APP not available, using LibreOffice (fonts approximated)" >&2
      render_libreoffice
    fi
    ;;
  *) echo "render: RENDERER must be auto, com or libreoffice" >&2; exit 2 ;;
esac
count=$(find "$out" -maxdepth 1 -name "$UNIT-*.png" | wc -l)
((count > 0)) || { echo "render: no $UNIT PNG was produced" >&2; exit 1; }
echo "rendered $count ${UNIT}s"
echo "$out"
