from eval.fleurs import pair_rows
from eval.metrics import chrf, corpus_chrf, normalize_en, percentile, wer


def test_normalize_en():
    assert normalize_en("Hello, World! It's 5 o'clock.") == "hello world it's 5 o'clock"


def test_wer_ignores_case_and_punctuation():
    assert wer(["Hello, world."], ["hello world"]) == 0.0
    assert wer(["a b c d"], ["a b x d"]) == 0.25


def test_chrf_identical_is_100():
    assert chrf("你好世界", "你好世界") == 100


def test_corpus_chrf_lower_for_worse():
    refs = ["今天天氣很好", "我喜歡貓"]
    assert corpus_chrf(refs, refs) > corpus_chrf(["今天下雨", "我喜歡狗"], refs)


def test_percentile():
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5.5
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == 9.1


def test_pair_rows_matches_by_id_one_recording_each():
    en = [
        ["1", "a.wav", "One.", "", "", "100", "M"],
        ["1", "b.wav", "One.", "", "", "100", "F"],
        ["2", "c.wav", "Two.", "", "", "100", "M"],
        ["3", "d.wav", "Three.", "", "", "100", "M"],
    ]
    zh = [["1", "x.wav", "一。"], ["3", "y.wav", "三。"], ["3", "z.wav", "三。"]]
    pairs = pair_rows(en, zh)
    assert [(p[0], p[1], p[2], p[3]) for p in pairs] == [("1", "a.wav", "One.", "一。"), ("3", "d.wav", "Three.", "三。")]
