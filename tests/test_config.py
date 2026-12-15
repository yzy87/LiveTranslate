from livetranslate.config import AppConfig, load_config, save_config
from livetranslate.paths import app_dir, models_dir


def test_roundtrip(tmp_path):
    p = tmp_path / "config.json"
    cfg = AppConfig(overlay_font_size=40, auto_language=True, overlay_geometry=[1, 2, 3, 4])
    save_config(cfg, p)
    assert load_config(p) == cfg


def test_missing_file_gives_defaults(tmp_path):
    assert load_config(tmp_path / "nope.json") == AppConfig()


def test_corrupt_config_falls_back(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{not json", encoding="utf-8")
    assert load_config(p) == AppConfig()
    assert (tmp_path / "config.json.bad").exists()  # 保留壞檔方便除錯


def test_unknown_and_wrong_type_keys_ignored(tmp_path):
    p = tmp_path / "config.json"
    p.write_text('{"overlay_font_size": "big", "foo": 1, "auto_language": true}', encoding="utf-8")
    cfg = load_config(p)
    assert cfg.overlay_font_size == 28 and cfg.auto_language is True


def test_invalid_enum_value_falls_back(tmp_path):
    p = tmp_path / "config.json"
    p.write_text('{"device": "tpu", "translator_mode": "external"}', encoding="utf-8")
    cfg = load_config(p)
    assert cfg.device == "auto" and cfg.translator_mode == "external"


def test_app_dir_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("LIVETRANSLATE_HOME", str(tmp_path / "home"))
    assert app_dir() == tmp_path / "home" and app_dir().is_dir()
    assert models_dir() == tmp_path / "home" / "models" and models_dir().is_dir()
