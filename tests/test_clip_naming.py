from pathlib import Path

import pytest

from gravatrabalho.storage import clip_naming as cn


def make(folder: Path, *names: str) -> None:
    for n in names:
        (folder / n).write_text(n)  # conteúdo = nome original, para rastrear


def names(folder: Path) -> list[str]:
    return [c.path.name for c in cn.list_clips(folder)]


def content(folder: Path, name: str) -> str:
    return (folder / name).read_text()


def test_filename_padding():
    assert cn.clip_filename(1) == "01.mp4"
    assert cn.clip_filename(12) == "12.mp4"
    assert cn.clip_filename(123) == "123.mp4"
    with pytest.raises(ValueError):
        cn.clip_filename(0)


def test_empty_folder_starts_at_one(tmp_path):
    assert cn.next_number(tmp_path) == 1
    assert not cn.has_gaps(tmp_path)


def test_list_ignores_other_files_and_sorts_numerically(tmp_path):
    make(tmp_path, "10.mp4", "2.mp4", "01.mp4", "notas.txt", "abc.mp4", "0.mp4", "03.MP4")
    (tmp_path / "final").mkdir()
    assert [c.number for c in cn.list_clips(tmp_path)] == [1, 2, 3, 10]


def test_next_number_is_max_plus_one(tmp_path):
    make(tmp_path, "01.mp4", "02.mp4", "05.mp4")
    assert cn.next_number(tmp_path) == 6


def test_gaps_and_renumber(tmp_path):
    make(tmp_path, "01.mp4", "02.mp4", "03.mp4", "05.mp4")
    assert cn.has_gaps(tmp_path)
    cn.renumber(tmp_path)
    assert names(tmp_path) == ["01.mp4", "02.mp4", "03.mp4", "04.mp4"]
    assert content(tmp_path, "04.mp4") == "05.mp4"
    assert not cn.has_gaps(tmp_path)


def test_renumber_handles_unpadded_names(tmp_path):
    make(tmp_path, "2.mp4", "7.mp4")
    cn.renumber(tmp_path)
    assert names(tmp_path) == ["01.mp4", "02.mp4"]
    assert content(tmp_path, "01.mp4") == "2.mp4"
    assert content(tmp_path, "02.mp4") == "7.mp4"


def test_save_new_number(tmp_path):
    make(tmp_path, "01.mp4")
    src = tmp_path / "tmp.mp4"
    src.write_text("novo")
    out = cn.save_clip(tmp_path, src, cn.next_number(tmp_path))
    assert out.name == "02.mp4" and out.read_text() == "novo"
    assert not src.exists()


def test_save_inserts_and_shifts_contiguous_run(tmp_path):
    make(tmp_path, "01.mp4", "02.mp4", "03.mp4", "04.mp4", "06.mp4")
    src = tmp_path / "tmp.mp4"
    src.write_text("novo")
    cn.save_clip(tmp_path, src, 3)
    assert names(tmp_path) == ["01.mp4", "02.mp4", "03.mp4", "04.mp4", "05.mp4", "06.mp4"]
    assert content(tmp_path, "03.mp4") == "novo"
    assert content(tmp_path, "04.mp4") == "03.mp4"
    assert content(tmp_path, "05.mp4") == "04.mp4"
    assert content(tmp_path, "06.mp4") == "06.mp4"  # não foi tocado


def test_save_into_gap_does_not_shift(tmp_path):
    make(tmp_path, "01.mp4", "03.mp4")
    src = tmp_path / "tmp.mp4"
    src.write_text("novo")
    cn.save_clip(tmp_path, src, 2)
    assert names(tmp_path) == ["01.mp4", "02.mp4", "03.mp4"]
    assert content(tmp_path, "03.mp4") == "03.mp4"


def test_save_rejects_zero(tmp_path):
    src = tmp_path / "tmp.mp4"
    src.write_text("x")
    with pytest.raises(ValueError):
        cn.save_clip(tmp_path, src, 0)
