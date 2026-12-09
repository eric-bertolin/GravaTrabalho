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


def test_parse_ffmpeg_header():
    from gravatrabalho.core.ffmpeg import parse_header

    text = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'x.mp4':
  Duration: 00:01:06.73, start: 0.000000, bitrate: 707 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(tv, progressive), 1920x1080 [SAR 1:1 DAR 16:9], 30 fps
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo, fltp"""
    info = parse_header(text)
    assert (info.width, info.height, info.has_audio) == (1920, 1080, True)
    assert abs(info.duration - 66.73) < 1e-6
    assert parse_header("Duration: N/A\n  Stream #0:0: Video: h264, 800x450").duration == 0
