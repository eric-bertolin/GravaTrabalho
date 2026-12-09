import subprocess
import threading
from pathlib import Path

import pytest

from gravatrabalho.core import ffmpeg
from gravatrabalho.merge.merger import MergeJob, alternative_path, build_filter, final_path


def test_final_path_uses_folder_name(tmp_path):
    folder = tmp_path / "Trabalho de Física"
    assert final_path(folder) == folder / "final" / "Trabalho de Física.mp4"


def test_alternative_path(tmp_path):
    p = tmp_path / "A.mp4"
    p.write_text("x")
    assert alternative_path(p).name == "A (2).mp4"
    (tmp_path / "A (2).mp4").write_text("x")
    assert alternative_path(p).name == "A (3).mp4"


def test_filter_letterbox_and_silence():
    f = build_filter([ffmpeg.MediaInfo(2.0, 800, 600, True), ffmpeg.MediaInfo(1.5, 1920, 1080, False)],
                     1920, 1080)
    assert "force_original_aspect_ratio=decrease" in f
    assert "pad=1920:1080" in f
    assert "anullsrc" in f and "duration=1.500" in f
    assert f.endswith("concat=n=2:v=1:a=1[vout][aout]")


def _make_clip(path: Path, size: str, dur: float, audio: bool):
    args = [ffmpeg.tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i",
            f"testsrc2=s={size}:r=24:d={dur}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=f=440:d={dur}"]
    args += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True)


@pytest.mark.slow
def test_real_merge_mixed_sizes(tmp_path):
    folder = tmp_path / "MeuTrabalho"
    folder.mkdir()
    _make_clip(folder / "01.mp4", "640x480", 1.0, True)    # 4:3
    _make_clip(folder / "02.mp4", "1280x720", 1.0, False)  # 16:9, sem áudio
    _make_clip(folder / "10.mp4", "500x900", 1.0, True)    # vertical
    done = threading.Event()
    result = {}

    def on_done(path, err):
        result.update(path=path, err=err)
        done.set()

    out = final_path(folder)
    MergeJob(folder, (1280, 720), out, lambda p: None, on_done).start()
    assert done.wait(120)
    assert result["err"] is None, result["err"]
    info = ffmpeg.probe(out)
    assert (info.width, info.height) == (1280, 720)
    assert info.has_audio
    assert 2.8 < info.duration < 3.3
