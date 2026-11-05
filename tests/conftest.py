import pptx_new
import pytest
from pptx import Presentation


@pytest.fixture
def blank(tmp_path):
    """Path of a fresh 16:9 deck with no slides."""
    path = tmp_path / "blank.pptx"
    pptx_new.new_deck(path)
    return path


@pytest.fixture
def prs(blank):
    return Presentation(blank)


def titled(prs, title, layout="Title Only"):
    """Add a slide with a title (helper for tests)."""
    lay = next(lay for lay in prs.slide_layouts if lay.name == layout)
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = title
    return s
