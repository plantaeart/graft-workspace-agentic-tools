# Sourced by render.sh. Excel recalculates a copy, prints it to PDF (ExportAsFixedFormat), pdftoppm makes the PNGs.
# A workbook has no slides: UNIT=sheet names the PNGs sheet-NN.png where NN is the PRINTED PAGE number counted over the
# whole workbook, sheets in tab order. A sheet that does not fit on one page continues on the following numbers, so
# sheet-NN is not "NN-th sheet" as soon as one sheet spans several pages, and hidden or empty sheets print nothing.
# To keep wide tables readable, a sheet whose page setup is the default (zoom 100%) is scaled to one page wide in the
# temporary copy; sheets with their own fit-to-pages setup or print area are left alone. The blank space around the
# printed content is cropped from the PNGs (PIL) so that tables are readable at the viewer's size.
UNIT=sheet
COM_APP=Excel.Application

render_com() {
  com_begin
  ps "
    \$ErrorActionPreference = 'Stop'
    \$app = New-Object -ComObject Excel.Application
    try {
      \$app.Visible = \$false; \$app.DisplayAlerts = \$false
      \$wb = \$app.Workbooks.Open('$tmp_win\\doc.$ext', 0, \$true)
      \$app.CalculateFull()
      foreach (\$ws in \$wb.Worksheets) {
        try {
          if (\$ws.PageSetup.Zoom -ne \$false) { \$ws.PageSetup.Zoom = \$false; \$ws.PageSetup.FitToPagesWide = 1; \$ws.PageSetup.FitToPagesTall = \$false }
        } catch { }
      }
      \$wb.ExportAsFixedFormat(0, '$tmp_win\\doc.pdf')
      \$wb.Close(\$false)
    } finally { \$app.Quit() }
  "
  [[ -f $tmp_lin/doc.pdf ]] || { echo "render: Excel produced no PDF (empty or hidden sheets only?)" >&2; exit 1; }
  pdf_to_pngs "$tmp_lin/doc.pdf"
  python3 - "$out" <<'PY' || true
import sys
from pathlib import Path
from PIL import Image, ImageChops
for f in Path(sys.argv[1]).glob("sheet-*.png"):
    im = Image.open(f).convert("RGB")
    box = ImageChops.difference(im, Image.new("RGB", im.size, "white")).getbbox()
    if box:
        pad = 30
        im.crop((max(box[0] - pad, 0), max(box[1] - pad, 0), min(box[2] + pad, im.width), min(box[3] + pad, im.height))).save(f)
PY
}
