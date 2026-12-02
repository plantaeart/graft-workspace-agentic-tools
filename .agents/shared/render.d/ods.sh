# Sourced by render.sh. OpenDocument has no COM renderer: LibreOffice (soffice -> PDF -> pdftoppm) is the reference.
UNIT=sheet
COM_APP=

render_com() {
  echo "render: OpenDocument files render with LibreOffice only (RENDERER=libreoffice or auto)" >&2
  exit 2
}
