"""入力された解答の正誤判定。

仕様:
- 全角・半角、ひらがな・カタカナ、空白、記号を統一してから比べる
- 漢字は読み（ひらがな）にも変換し、正解の読みと一致すれば正解
- 問題ごとの別解リスト（aliases）も正解として扱う
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

try:  # 読み変換は pykakasi があるときだけ使う
    import pykakasi

    _KKS = pykakasi.kakasi()
except Exception:  # pragma: no cover
    _KKS = None

# 長音「ー」は意味を持つので残す
_PUNCT_RE = re.compile(r"[\s　・･.,，、。!！?？\-‐‑–—―〜~「」『』()（）\[\]［］【】\"'’‘“”:：;；/／]")
_PAREN_RE = re.compile(r"\s*[（(][^）)]*[）)]\s*")


def kata_to_hira(text: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def normalize(text: str) -> str:
    """表記ゆれをそろえる（NFKC → 小文字 → カタカナをひらがな → 記号と空白を除く）。"""
    text = unicodedata.normalize("NFKC", text or "")
    text = text.lower()
    text = kata_to_hira(text)
    return _PUNCT_RE.sub("", text)


@lru_cache(maxsize=4096)
def to_reading(text: str) -> str:
    """漢字かな交じりの文字列をひらがなの読みに変換する（pykakasi が無ければ normalize のみ）。"""
    norm = unicodedata.normalize("NFKC", text or "")
    if _KKS is not None:
        norm = "".join(item["hira"] for item in _KKS.convert(norm))
    return normalize(norm)


def strip_paren(text: str) -> str:
    """Wikipedia の曖昧さ回避「(〜)」を取り除く。例: 'マーキュリー (惑星)' → 'マーキュリー'"""
    return _PAREN_RE.sub("", text).strip()


def answer_variants(answer: str, aliases: list[str] | None = None) -> list[str]:
    variants = [answer, strip_paren(answer)] + list(aliases or [])
    seen, out = set(), []
    for v in variants:
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out


def is_correct(user_text: str, answer: str, aliases: list[str] | None = None,
               reading: str | None = None) -> bool:
    user_norm = normalize(user_text)
    if not user_norm:
        return False
    variants = answer_variants(answer, aliases)
    if user_norm in {normalize(v) for v in variants}:
        return True
    readings = {to_reading(v) for v in variants}
    if reading:
        readings.add(normalize(reading))
    return to_reading(user_text) in readings
