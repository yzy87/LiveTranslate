"""翻譯：呼叫 OpenAI 相容的 /v1/chat/completions（內建 llama-server、LM Studio、Ollama 都適用）。"""
import re
from collections import deque

import httpx


class TranslationError(Exception):
    """翻譯失敗（連不上、逾時、回應格式錯誤）。訊息會顯示在狀態列。"""


_SYSTEM = (
    "你是即時字幕翻譯員。把使用者給的英文句子翻成自然的繁體中文（台灣用語）。\n"
    "只輸出翻譯結果，不要解釋、不要加引號。人名、品牌、程式碼保留原文。"
)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def build_messages(text: str, context: list[str], context_size: int = 3) -> list[dict]:
    system = _SYSTEM
    recent = context[-context_size:] if context_size > 0 else []
    if recent:
        system += "\n以下是前文，只供理解上下文，不要翻譯：\n" + "\n".join(recent)
    return [{"role": "system", "content": system}, {"role": "user", "content": text}]


def parse_response(data: dict) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise TranslationError(f"翻譯伺服器回應格式錯誤：{str(data)[:200]}") from e
    if not isinstance(content, str):
        raise TranslationError("翻譯伺服器沒有回傳文字")
    text = _THINK.sub("", content).strip()
    if not text:
        raise TranslationError("翻譯結果是空的")
    return text


class Translator:
    def __init__(
        self,
        base_url: str,
        model: str = "",
        timeout: float = 15.0,
        context_size: int = 3,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.context_size = context_size
        self._context: deque[str] = deque(maxlen=max(context_size, 1))
        self._client = httpx.Client(timeout=timeout, transport=transport, trust_env=False)

    @property
    def context(self) -> list[str]:
        return list(self._context) if self.context_size > 0 else []

    def translate(self, text: str) -> str:
        body = {
            "messages": build_messages(text, self.context, self.context_size),
            "temperature": 0.2,
            "max_tokens": 256,
            "stream": False,
        }
        if self.model:
            body["model"] = self.model
        try:
            r = self._client.post(self.url, json=body)
            r.raise_for_status()
            data = r.json()
        except httpx.TimeoutException as e:
            raise TranslationError("翻譯逾時") from e
        except httpx.HTTPStatusError as e:
            raise TranslationError(f"翻譯伺服器錯誤 {e.response.status_code}") from e
        except (httpx.HTTPError, ValueError) as e:
            raise TranslationError(f"連不上翻譯伺服器：{e}") from e
        result = parse_response(data)
        self._context.append(text)
        return result

    def close(self) -> None:
        self._client.close()
