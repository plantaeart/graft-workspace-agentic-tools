import pytest

import work


@pytest.fixture(autouse=True)
def work_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(work, "WORK", tmp_path / "work")
    return tmp_path / "work"


def make_doc(work_dir, job, name, ext=".pptx", source=""):
    d = work_dir / job / name
    (d / "out").mkdir(parents=True)
    (d / f"source{ext}").write_text("original")
    (d / "doc.env").write_text(f"SOURCE={source}\n")
    return d


def test_doc_is_optional_only_when_the_job_has_one(work_dir):
    make_doc(work_dir, "j", "deck")
    assert work.resolve("j").name == "deck"
    make_doc(work_dir, "j", "report", ".docx")
    with pytest.raises(SystemExit, match="2 docs.*deck, report"):
        work.resolve("j")
    assert work.resolve("j", "report").fmt == "docx"
    with pytest.raises(SystemExit, match="no doc 'nope'"):
        work.resolve("j", "nope")


def test_unknown_job_and_bad_names_are_rejected():
    with pytest.raises(SystemExit, match="no job 'x'"):
        work.resolve("x")
    with pytest.raises(SystemExit, match="must match"):
        work.resolve("../etc")


def test_source_extension_selects_the_format(work_dir):
    make_doc(work_dir, "j", "a", ".xlsx")
    make_doc(work_dir, "j", "b", ".potx")
    assert [(d.name, d.fmt) for d in work.docs("j")] == [("a", "xlsx"), ("b", "pptx")]


def test_blank_pptx_creates_the_working_folder(work_dir):
    work.blank("j", "My Deck.pptx")
    d = work_dir / "j" / "my-deck"
    assert all((d / f).exists() for f in ("source.pptx", "doc.env", "build.py", "theme.json", "inventory.md", "out"))
    assert work.resolve("j").original is None
    with pytest.raises(SystemExit, match="already exists"):
        work.blank("j", "my-deck.pptx")


def test_blank_rejects_unmanaged_extensions():
    with pytest.raises(SystemExit, match="blank document must be named"):
        work.blank("j", "notes.csv")


def test_publish_keeps_the_first_original_as_prev(work_dir, tmp_path):
    original = tmp_path / "client.docx"
    original.write_text("old")
    d = make_doc(work_dir, "j", "client", ".docx", source=str(original))
    with pytest.raises(SystemExit, match="nothing built yet"):
        work.publish("j", None)
    (d / "out" / "client.docx").write_text("new")
    work.publish("j", None)
    assert original.read_text() == "new"
    assert (tmp_path / "client_prev.docx").read_text() == "old"
    (d / "out" / "client.docx").write_text("newer")
    work.publish("j", None)
    assert original.read_text() == "newer"
    assert (tmp_path / "client_prev.docx").read_text() == "old"  # the real original survives a second publish


def test_publish_refuses_a_document_made_from_scratch(work_dir):
    d = make_doc(work_dir, "j", "fresh")
    (d / "out" / "fresh.pptx").write_text("x")
    with pytest.raises(SystemExit, match="made from scratch"):
        work.publish("j", None)


def test_delete_one_doc_or_the_whole_job(work_dir):
    make_doc(work_dir, "j", "a")
    make_doc(work_dir, "j", "b")
    work.delete("j", "a")
    assert [d.name for d in work.docs("j")] == ["b"]
    with pytest.raises(SystemExit, match="no doc 'zzz'"):
        work.delete("j", "zzz")
    work.delete_job("j")
    assert not (work_dir / "j").exists()


def test_a_failed_new_leaves_no_half_made_folder(work_dir, monkeypatch):
    def boom(*_args, **_kwargs):
        raise SystemExit("inventory crashed")

    monkeypatch.setattr(work, "scaffold", boom)
    with pytest.raises(SystemExit, match="inventory crashed"):
        work.blank("j", "deck.pptx")
    assert not (work_dir / "j").exists()  # neither the doc nor its empty job: the retry works


def test_list_ignores_stray_folders(work_dir, capsys):
    make_doc(work_dir, "j", "deck")
    (work_dir / "Bad Name").mkdir()
    work.list_jobs()
    out = capsys.readouterr().out
    assert "deck" in out and "Bad Name" not in out


def test_decompile_never_overwrites_an_edited_script(work_dir, monkeypatch):
    d = make_doc(work_dir, "j", "deck")
    calls = []
    monkeypatch.setattr(work, "py", lambda fmt, kind, *args: calls.append(args[-1]) or args[-1].write_text("generated"))
    work.decompile("j", None)
    (d / "build_from_scratch.py").write_text("my edits")
    work.decompile("j", None)
    assert (d / "build_from_scratch.py").read_text() == "my edits"
    assert (d / "build_from_scratch.new.py").read_text() == "generated"
    assert [c.name for c in calls] == ["build_from_scratch.py", "build_from_scratch.new.py"]


def test_delete_preview_flags_edited_scripts_and_deletes_nothing(work_dir, capsys):
    work.blank("j", "deck.pptx")
    work.blank("j", "notes.docx")
    (work_dir / "j" / "deck" / "build.py").write_text("my edits")
    (work_dir / "j" / "notes" / "build_from_scratch.py").write_text("generated")
    (work_dir / "Stray").mkdir()
    work.delete_preview()
    out = capsys.readouterr().out
    assert "deck (pptx): build.py (EDITED)" in out
    assert "notes (docx): build.py (skeleton), build_from_scratch.py (generated, may hold edits)" in out
    assert "also removed by delete-all: Stray" in out
    assert (work_dir / "j" / "deck" / "build.py").read_text() == "my edits" and (work_dir / "Stray").is_dir()


@pytest.mark.parametrize(
    ("ext", "fmt"),
    [(".odp", "odp"), (".otp", "odp"), (".odt", "odt"), (".ott", "odt"), (".ods", "ods"), (".ots", "ods")],
)
def test_opendocument_files_dispatch_to_their_own_skill(work_dir, ext, fmt):
    make_doc(work_dir, "j", "doc", ext)
    doc = work.resolve("j")
    assert doc.fmt == fmt
    assert work.script(fmt, "new").name == f"{fmt}_new.py"
    assert work.env()[f"{fmt.upper()}_KIT"].endswith(f"skills/{fmt}/scripts")
