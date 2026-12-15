import json

import httpx
import pytest

from livetranslate.translator import TranslationError, Translator, build_messages, parse_response


def test_build_messages_has_rules_and_context():
    msgs = build_messages("Hi.", ["a", "b", "c", "d"])
    sys = msgs[0]["content"]
    assert msgs[0]["role"] == "system" and "台灣" in sys and "只輸出翻譯" in sys
    assert "b\nc\nd" in sys and "a\n" not in sys
    assert msgs[-1] == {"role": "user", "content": "Hi."}


def test_build_messages_without_context():
    sys = build_messages("Hi.", [])[0]["content"]
    assert "前文" not in sys


def test_parse_strips_think():
    data = {"choices": [{"message": {"content": "<think>x</think>\n 你好 "}}]}
    assert parse_response(data) == "你好"


def test_parse_empty_raises():
    with pytest.raises(TranslationError):
        parse_response({"choices": [{"message": {"content": "  "}}]})


def test_parse_malformed_raises():
    with pytest.raises(TranslationError):
        parse_response({"error": "boom"})


def test_connection_refused_raises():
    with pytest.raises(TranslationError):
        Translator("http://127.0.0.1:9/v1", timeout=1).translate("hi")


def _mock(replies, seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": replies.pop(0)}}]})

    return httpx.MockTransport(handler)


def test_translate_with_mock_server():
    seen = []
    tr = Translator("http://x/v1", model="m", transport=_mock(["你好。", "再見。"], seen))
    assert tr.translate("Hello.") == "你好。"
    assert tr.translate("Bye.") == "再見。"
    assert seen[0]["model"] == "m" and seen[0]["temperature"] == 0.2
    assert "Hello." not in seen[0]["messages"][0]["content"]
    assert "Hello." in seen[1]["messages"][0]["content"]  # 第二次帶上第一句當上下文


def test_http_error_raises_and_context_unchanged():
    def handler(request):
        return httpx.Response(500, text="oops")

    tr = Translator("http://x/v1", transport=httpx.MockTransport(handler))
    with pytest.raises(TranslationError):
        tr.translate("Hello.")
    assert tr.context == []
