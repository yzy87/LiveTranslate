"""評測指標：WER（辨識錯字率）、chrF（翻譯與參考譯文的字元相似度）、百分位數。"""
import re

import jiwer
import numpy as np
import sacrebleu


def normalize_en(text: str) -> str:
    """小寫、去掉標點（保留撇號），讓 WER 只比較用字。"""
    return " ".join(re.sub(r"[^a-z0-9' ]", " ", text.lower()).split())


def wer(refs: list[str], hyps: list[str]) -> float:
    return jiwer.wer([normalize_en(r) for r in refs], [normalize_en(h) for h in hyps])


def chrf(hyp: str, ref: str) -> float:
    return sacrebleu.sentence_chrf(hyp, [ref]).score


def corpus_chrf(hyps: list[str], refs: list[str]) -> float:
    return sacrebleu.corpus_chrf(hyps, [refs]).score


def percentile(values: list[float], q: float) -> float:
    return float(np.percentile(values, q))
