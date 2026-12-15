from livetranslate.transcript import TranscriptLog
from livetranslate.types import SubtitleLine


def _line(src, tr, s, e):
    return SubtitleLine(src, tr, "en", s, e, 1.0)


def test_srt_format():
    log = TranscriptLog()
    log.add(_line("Hello world.", "你好，世界。", 1.0, 3.5))
    log.add(_line("Bye.", None, 61.25, 62.0))
    assert log.to_srt() == (
        "1\n00:00:01,000 --> 00:00:03,500\nHello world.\n你好，世界。\n\n"
        "2\n00:01:01,250 --> 00:01:02,000\nBye.\n（翻譯失敗）\n"
    )


def test_srt_hours():
    log = TranscriptLog()
    log.add(_line("Late.", "晚了。", 3725.5, 3727.0))
    assert "01:02:05,500 --> 01:02:07,000" in log.to_srt()


def test_txt_format():
    log = TranscriptLog()
    log.add(_line("Hello world.", "你好，世界。", 1.0, 3.5))
    assert log.to_txt() == "[00:00:01] Hello world.\n           你好，世界。\n"


def test_save_by_extension_with_bom(tmp_path):
    log = TranscriptLog()
    log.add(_line("Hello world.", "你好，世界。", 1.0, 3.5))
    log.save(tmp_path / "a.srt")
    log.save(tmp_path / "a.txt")
    srt = (tmp_path / "a.srt").read_bytes()
    assert srt.startswith(b"\xef\xbb\xbf")
    assert srt.decode("utf-8-sig") == log.to_srt()
    assert (tmp_path / "a.txt").read_text(encoding="utf-8-sig") == log.to_txt()


def test_empty_log():
    assert TranscriptLog().to_srt() == "" and TranscriptLog().to_txt() == ""
