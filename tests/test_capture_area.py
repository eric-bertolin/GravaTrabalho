import pytest

from gravatrabalho.core.capture_area import AreaError, crop_values, normalize
from gravatrabalho.core.video_capture import build_command
from gravatrabalho.storage.folder_config import Rect


def test_normalize_clips_to_screen_and_even():
    r = normalize(Rect(-10, 5, 1001, 3000), 1920, 1080)
    assert r == Rect(0, 5, 990, 1074)


def test_normalize_too_small():
    with pytest.raises(AreaError):
        normalize(Rect(1900, 1060, 200, 200), 1920, 1080)


def test_crop_values():
    assert crop_values(Rect(100, 50, 1000, 600), 1920, 1080) == {
        "crop_left": 100, "crop_top": 50, "crop_right": 820, "crop_bottom": 430}


def test_build_command_contains_crop_and_cursor(tmp_path):
    cmd = build_command(Rect(0, 0, 1920, 1080), (1920, 1080), tmp_path / "a.mkv",
                        show_cursor=False, encoder="libx264")
    src = cmd[cmd.index("-i") + 1]
    assert "capture_cursor=0" in src and "crop_right=0" in src
    assert "libx264" in cmd and cmd[-1].endswith("a.mkv")
