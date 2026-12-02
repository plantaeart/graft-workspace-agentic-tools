import shutil
import subprocess
import zipfile

import pytest
from odf_core import NS, Package, a1_to_odf, col_index, col_letter, odf_to_a1, sub, to_cm, xp


def test_save_keeps_mimetype_first_and_stored(tmp_path):
    pkg = Package.new("text")
    out = tmp_path / "a.odt"
    pkg.save(out)
    with zipfile.ZipFile(out) as z:
        first = z.infolist()[0]
        assert first.filename == "mimetype"
        assert first.compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype") == b"application/vnd.oasis.opendocument.text"


def test_untouched_parts_survive_a_roundtrip_byte_for_byte(tmp_path):
    pkg = Package.new("spreadsheet")
    pkg.put("Pictures/x.png", b"\x89PNG-bytes", "image/png")
    first = tmp_path / "1.ods"
    pkg.save(first)
    again = Package.open(first)
    assert again.content is not None  # parsed and re-serialised
    second = tmp_path / "2.ods"
    again.save(second)
    with zipfile.ZipFile(second) as z:
        assert z.read("Pictures/x.png") == b"\x89PNG-bytes"
        assert z.read("styles.xml") == zipfile.ZipFile(first).read("styles.xml")


def test_added_parts_are_listed_in_the_manifest(tmp_path):
    pkg = Package.new("presentation")
    href = pkg.add_picture(b"img", "PNG")
    out = tmp_path / "a.odp"
    pkg.save(out)
    man = Package.open(out).xml("META-INF/manifest.xml")
    assert xp(man, f'manifest:file-entry[@manifest:full-path="{href}"]/@manifest:media-type') == ["image/png"]
    assert href == "Pictures/img001.png"


def test_auto_style_is_reused_and_names_never_collide():
    pkg = Package.new("text")
    a = pkg.auto_style("paragraph", {"text": {"fo:font-weight": "bold"}})
    assert pkg.auto_style("paragraph", {"text": {"fo:font-weight": "bold"}}) == a
    b = pkg.auto_style("paragraph", {"text": {"fo:font-weight": "normal"}})
    assert a != b
    assert len(xp(pkg.content, "//style:style")) == 2


def test_open_rejects_non_odf(tmp_path):
    bad = tmp_path / "x.odt"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("content.xml", "<a/>")
    with pytest.raises(ValueError, match="not an OpenDocument"):
        Package.open(bad)


@pytest.mark.parametrize(
    ("a1", "odf"),
    [
        ("=SUM(A1:B2)", "of:=SUM([.A1:.B2])"),
        ("=A1+$B$2", "of:=[.A1]+[.$B$2]"),
        ("=SUM(A1,Sheet2!C3)", "of:=SUM([.A1];[Sheet2.C3])"),
        ('=IF(A1>0,"A1, B2",LOG10(10))', 'of:=IF([.A1]>0;"A1, B2";LOG10(10))'),
        ("='My Sheet'!A1:B2", "of:=['My Sheet'.A1:.B2]"),
    ],
)
def test_formula_roundtrip(a1, odf):
    assert a1_to_odf(a1) == odf
    assert odf_to_a1(odf) == a1


def test_columns_and_lengths():
    assert [col_letter(n) for n in (1, 26, 27, 703)] == ["A", "Z", "AA", "AAA"]
    assert col_index("AA") == 27
    assert to_cm("1in") == pytest.approx(2.54)
    with pytest.raises(ValueError, match="not an ODF length"):
        to_cm("12")


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not on PATH")
def test_libreoffice_opens_a_package_we_wrote(tmp_path):
    pkg = Package.new("text")
    p = sub(pkg.body, "text:p")
    p.text = "hello"
    out = tmp_path / "a.odt"
    pkg.save(out)
    subprocess.run(
        ["soffice", "--headless", "--convert-to", "txt:Text", "--outdir", str(tmp_path), str(out)],
        check=True,
        capture_output=True,
    )
    assert (tmp_path / "a.txt").read_text(encoding="utf-8-sig").strip() == "hello"
    assert "text" in NS
