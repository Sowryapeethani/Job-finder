from pathlib import Path

import pytest

from scout.profile import ProfileError, load_profile


def test_load_profile_sample():
    p = load_profile(Path("data/profile.sample.md"))
    assert "Python" in p.skills and any(c.heading == "Projects" for c in p.chunks)


def test_load_profile_missing_file(tmp_path):
    with pytest.raises(ProfileError, match=r"Profile not found at .*missing\.md.*profile\.sample\.md"):
        load_profile(tmp_path / "missing.md")


def test_load_profile_empty_file(tmp_path):
    f = tmp_path / "p.md"
    f.write_text("  \n")
    with pytest.raises(ProfileError, match="is empty"):
        load_profile(f)


def test_load_profile_no_skills(tmp_path):
    f = tmp_path / "p.md"
    f.write_text("## Summary\nHello\n")
    with pytest.raises(ProfileError, match="Add a '## Skills' section"):
        load_profile(f)


def test_skills_split_commas(tmp_path):
    f = tmp_path / "p.md"
    f.write_text("## Skills\n- Python, SQL\n- C++\n")
    assert load_profile(f).skills == ["Python", "SQL", "C++"]


def test_chunks_split_on_headings(tmp_path):
    f = tmp_path / "p.md"
    f.write_text("Intro text\n\n## Skills\n- Go\n\n## Projects\nBuilt a thing\n")
    heads = [c.heading for c in load_profile(f).chunks]
    assert heads == ["Intro", "Skills", "Projects"]


def test_profile_saved_with_bom_is_read_correctly(tmp_path):
    f = tmp_path / "p.md"
    f.write_bytes(b"\xef\xbb\xbf## Skills\n- Python\n")  # what Notepad's "UTF-8 with BOM" writes
    assert load_profile(f).skills == ["Python"]
