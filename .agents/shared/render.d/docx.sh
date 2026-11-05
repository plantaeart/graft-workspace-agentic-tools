# Sourced by render.sh. Word has no per-page PNG export: it exports one PDF, pdftoppm makes the PNGs.
UNIT=page
COM_APP=Word.Application

render_com() {
  com_begin
  ps "
    \$ErrorActionPreference = 'Stop'
    \$app = New-Object -ComObject Word.Application
    \$app.Visible = \$false
    \$app.DisplayAlerts = 0
    try {
      \$d = \$app.Documents.Open('$tmp_win\\doc.$ext', \$false, \$true, \$false)
      \$d.ExportAsFixedFormat('$tmp_win\\doc.pdf', 17)
      \$d.Close(\$false)
    } finally { \$app.Quit() }
  "
  pdf_to_pngs "$tmp_lin/doc.pdf"
}
