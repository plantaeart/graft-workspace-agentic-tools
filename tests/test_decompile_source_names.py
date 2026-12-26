"""An attached file is decompiled under its own name, so the name is as untrusted as the document."""

import ast

import docx_decompile
import docx_new
import odp_decompile
import odp_new
import ods_decompile
import ods_new
import odt_decompile
import odt_new
import pptx_decompile
import pptx_new
import pytest
import xlsx_decompile
import xlsx_new
from conftest import injected_names

NAME = 'a""" + INJECTED_name() + """b\\'
FORMATS = {
    "pptx": (pptx_new.new_deck, pptx_decompile.decompile),
    "docx": (docx_new.new_doc, docx_decompile.decompile),
    "xlsx": (xlsx_new.new_workbook, xlsx_decompile.decompile),
    "odp": (odp_new.new_deck, odp_decompile.decompile),
    "odt": (odt_new.new_document, odt_decompile.decompile),
    "ods": (ods_new.new_workbook, ods_decompile.decompile),
}


@pytest.mark.parametrize("ext", FORMATS)
def test_a_hostile_file_name_cannot_become_code(ext, tmp_path):
    new, decompile = FORMATS[ext]
    plain = tmp_path / f"plain.{ext}"
    new(plain)
    src = plain.rename(tmp_path / f"{NAME}.{ext}")
    script = tmp_path / "build_from_scratch.py"
    decompile(src, script)
    assert injected_names(script) == []
    if ext in ("pptx", "odp", "odt"):  # these scripts open the source by name: it must still be the same name
        tree = ast.parse(script.read_text(encoding="utf-8"))
        assert src.name in [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)]
