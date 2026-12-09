import json

from gravatrabalho.storage.folder_config import (
    CONFIG_NAME,
    MODE_REGION,
    FolderConfig,
    Rect,
    WindowRef,
)
from gravatrabalho.storage.settings import AppSettings


def test_defaults_when_missing(tmp_path):
    cfg = FolderConfig.load(tmp_path)
    assert cfg.mode == "screen"
    assert cfg.show_cursor is True
    assert cfg.highlight_clicks is False
    assert cfg.output_size == (1920, 1080)


def test_roundtrip_and_overwrite_hidden(tmp_path):
    cfg = FolderConfig(mode=MODE_REGION, region=Rect(10, 20, 640, 480),
                       window=WindowRef("Doc - Word", "WINWORD.EXE", "OpusApp"),
                       show_cursor=False, highlight_clicks=True, output_resolution="1280x720")
    cfg.save(tmp_path)
    cfg.save(tmp_path)  # salvar de novo com o arquivo oculto não pode falhar
    loaded = FolderConfig.load(tmp_path)
    assert loaded.mode == MODE_REGION
    assert loaded.region == Rect(10, 20, 640, 480)
    assert loaded.window.exe == "WINWORD.EXE"
    assert loaded.show_cursor is False and loaded.highlight_clicks is True
    assert loaded.output_size == (1280, 720)


def test_corrupt_or_invalid_values_fall_back(tmp_path):
    (tmp_path / CONFIG_NAME).write_text(json.dumps({"mode": "xyz", "region": {"x": 1},
                                                    "output_resolution": "1x1"}))
    cfg = FolderConfig.load(tmp_path)
    assert cfg.mode == "screen" and cfg.region is None and cfg.output_resolution == "1920x1080"
    (tmp_path / CONFIG_NAME).unlink()
    (tmp_path / CONFIG_NAME).write_text("{não é json")
    assert FolderConfig.load(tmp_path).mode == "screen"


def test_app_settings_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    s = AppSettings(root_folder="C:/raiz", last_folder="C:/raiz/T1")
    s.save(p)
    assert AppSettings.load(p) == s
    assert AppSettings.load(tmp_path / "nada.json").root_folder  # sempre tem raiz padrão
