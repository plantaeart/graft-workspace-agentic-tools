#!/usr/bin/env bash
# Render every slide of a .pptx to PNG: <out-dir>/slide-01.png, slide-02.png, ...
#
# Usage: render.sh deck.pptx out-dir [width-px]
# RENDERER=auto (default) | powerpoint | libreoffice
#   powerpoint : real PowerPoint through COM from WSL (reference rendering: true fonts and layout)
#   libreoffice: soffice -> PDF -> pdftoppm; from the flake's `render` shell when soffice is not on PATH.
#                Fonts may be substituted: text fit is approximate.
set -euo pipefail

deck=$(realpath "$1")
out=$(realpath -m "$2")
width=${3:-1600}
renderer=${RENDERER:-auto}
root=${PPTX_ROOT:-$(git -C "$(dirname "$(realpath "$0")")" rev-parse --show-toplevel)}

[[ -f $deck ]] || { echo "render: no such deck: $deck" >&2; exit 2; }
mkdir -p "$out"
rm -f "$out"/slide-*.png

has_powerpoint() {
  command -v powershell.exe >/dev/null 2>&1 &&
    powershell.exe -NoProfile -Command \
      "try { \$a = New-Object -ComObject PowerPoint.Application; \$a.Quit(); 'yes' } catch { 'no' }" \
      2>/dev/null | tr -d '\r' | grep -qx yes
}

render_powerpoint() {
  # PowerPoint cannot always open \\wsl.localhost paths: work in the Windows temp folder.
  local wtemp tmp_win tmp_lin
  wtemp=$(cmd.exe /c 'echo %TEMP%' 2>/dev/null | tr -d '\r')
  tmp_win="$wtemp\\pptx-render-$$"
  tmp_lin=$(wslpath -u "$tmp_win")
  mkdir -p "$tmp_lin"
  cp "$deck" "$tmp_lin/deck.pptx"
  powershell.exe -NoProfile -Command "
    \$ErrorActionPreference = 'Stop'
    \$app = New-Object -ComObject PowerPoint.Application
    \$p = \$app.Presentations.Open('$tmp_win\\deck.pptx', \$true, \$false, \$false)
    \$h = [int]($width * \$p.PageSetup.SlideHeight / \$p.PageSetup.SlideWidth)
    \$i = 1
    foreach (\$s in \$p.Slides) { \$s.Export(('$tmp_win\\slide-{0:D2}.png' -f \$i), 'PNG', $width, \$h); \$i++ }
    \$p.Close(); \$app.Quit()
    'rendered ' + (\$i - 1) + ' slides (PowerPoint)'
  " | tr -d '\r'
  mv "$tmp_lin"/slide-*.png "$out"/
  rm -rf "$tmp_lin"
}

render_libreoffice() {
  local tmp
  tmp=$(mktemp -d)
  local cmd="soffice --headless --convert-to pdf --outdir '$tmp' '$deck' >/dev/null &&
             pdftoppm -png -scale-to-x $width -scale-to-y -1 '$tmp'/*.pdf '$tmp/slide'"
  if command -v soffice >/dev/null && command -v pdftoppm >/dev/null; then
    bash -c "$cmd"
  else
    nix develop "$root#render" --command bash -c "$cmd"
  fi
  # pdftoppm pads to the page count's width (slide-1 / slide-01 / slide-001): normalise to 2 digits.
  local f n
  for f in "$tmp"/slide-*.png; do
    n=$(basename "$f" .png); n=$((10#${n#slide-}))
    mv "$f" "$(printf '%s/slide-%02d.png' "$out" "$n")"
  done
  rm -rf "$tmp"
  echo "rendered $(ls "$out"/slide-*.png | wc -l) slides (LibreOffice)"
}

case $renderer in
  powerpoint) render_powerpoint ;;
  libreoffice) render_libreoffice ;;
  auto) if has_powerpoint; then render_powerpoint; else render_libreoffice; fi ;;
  *) echo "render: RENDERER must be auto, powerpoint or libreoffice" >&2; exit 2 ;;
esac
echo "$out"
