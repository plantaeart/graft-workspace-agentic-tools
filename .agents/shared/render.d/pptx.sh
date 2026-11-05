# Sourced by render.sh. PowerPoint exports one PNG per slide directly (no PDF step).
UNIT=slide
COM_APP=PowerPoint.Application

render_com() {
  com_begin
  ps "
    \$ErrorActionPreference = 'Stop'
    \$app = New-Object -ComObject PowerPoint.Application
    \$p = \$app.Presentations.Open('$tmp_win\\doc.$ext', \$true, \$false, \$false)
    \$h = [int]($width * \$p.PageSetup.SlideHeight / \$p.PageSetup.SlideWidth)
    \$i = 1
    foreach (\$s in \$p.Slides) { \$s.Export(('$tmp_win\\slide-{0:D2}.png' -f \$i), 'PNG', $width, \$h); \$i++ }
    \$p.Close(); \$app.Quit()
  "
  com_end
}
