import json

from yta.config import ALLOWED_FORMATS, Config, load_config, save_config


def test_defaults_when_file_missing(tmp_path):
    cfg = load_config(tmp_path / "nope.json")
    assert cfg.audio_format == "mp3"
    assert cfg.parallel == 2
    assert cfg.output_dir.endswith("Music/youtube")


def test_save_then_load_roundtrip(tmp_path):
    path = tmp_path / "sub" / "config.json"  # parent dir must be created
    save_config(Config(audio_format="flac", output_dir="/tmp/out", parallel=3), path)
    cfg = load_config(path)
    assert cfg == Config(audio_format="flac", output_dir="/tmp/out", parallel=3)


def test_corrupt_file_falls_back_to_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json!!")
    assert load_config(path) == Config()


def test_invalid_values_are_sanitized(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(
        {"audio_format": "exe", "output_dir": "", "parallel": 99}))
    cfg = load_config(path)
    assert cfg.audio_format == "mp3"
    assert cfg.output_dir == Config().output_dir
    assert cfg.parallel == 4  # clamped into 1-4


def test_allowed_formats():
    assert ALLOWED_FORMATS == ("mp3", "m4a", "opus", "flac", "wav")
