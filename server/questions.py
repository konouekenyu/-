"""問題データの読み込み。

形式（1問）:
{
  "id": "s001", "genre": "地理", "question": "...", "answer": "琵琶湖",
  "aliases": ["別解"], "reading": "びわこ",   # 省略可
  "source": "出典"                             # 省略可（画面に表示する）
}
JAQKET は scripts/convert_jaqket.py でこの形式に変換する。
"""
from __future__ import annotations

import json
import random
from pathlib import Path


def load_questions(paths: list[str | Path]) -> list[dict]:
    questions: list[dict] = []
    for p in paths:
        p = Path(p)
        text = p.read_text(encoding="utf-8")
        if p.suffix == ".jsonl":
            items = [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            items = json.loads(text)
        for q in items:
            q.setdefault("genre", "その他")
            q.setdefault("aliases", [])
            questions.append(q)
    if not questions:
        raise ValueError("問題が1問もありません")
    return questions


def genres(questions: list[dict]) -> list[str]:
    return sorted({q["genre"] for q in questions})


def pick(questions: list[dict], num: int, genre: str | None = None,
         rng: random.Random | None = None) -> list[dict]:
    rng = rng or random.Random()
    pool = [q for q in questions if not genre or genre == "all" or q["genre"] == genre]
    if not pool:
        pool = list(questions)
    return rng.sample(pool, min(num, len(pool)))
