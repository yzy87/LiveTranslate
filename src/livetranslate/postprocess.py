"""把模型輸出統一轉成繁體中文（台灣用語）。"""
from functools import lru_cache

import opencc


@lru_cache(maxsize=1)
def _converter() -> opencc.OpenCC:
    return opencc.OpenCC("s2twp")


def to_traditional(text: str) -> str:
    return _converter().convert(text) if text else text
