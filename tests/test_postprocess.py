from livetranslate.postprocess import to_traditional


def test_s2twp_vocabulary():
    assert to_traditional("软件和网络") == "軟體和網路"


def test_traditional_input_unchanged():
    assert to_traditional("我們來看看") == "我們來看看"


def test_empty_string():
    assert to_traditional("") == ""
