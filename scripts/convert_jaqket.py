"""JAQKET（AI王 〜クイズAI日本一決定戦〜 のデータセット）を、このゲームの問題形式に変換する。

データは AI王の公式ページ（https://sites.google.com/view/project-aio/dataset）から
自分でダウンロードしてください。出題には CC BY-SA 4.0 で公開されている dev / test を使います。
（train は学術利用のみのライセンスです。）データそのものは GitHub に置きません。

対応する入力:
  - TSV（AI王 公式配布の qas/aio_01_dev.tsv など）: 1行1問「問題文<TAB>正解のリスト」
  - JSONL / JSON の配列 / .gz:
      JAQKET v1 形式 : {"qid", "question", "answer_entity", ...}
      JAQKET v2 形式 : {"qid", "question", "answers": ["正解", "別解", ...], ...}

使い方（リポジトリのいちばん上のフォルダで）:
  python scripts/convert_jaqket.py ダウンロードしたファイル1 [ファイル2 ...] --out data/jaqket.json

ジャンルは scripts/genre_rules.py のキーワードで自動で決めます（スポーツ、歴史、地理など）。
data/jaqket.json があれば、サーバーは起動時に自動でそれを出題に使います。
"""
from __future__ import annotations

import argparse
import ast
import gzip
import json
import re
from pathlib import Path

try:  # python scripts/convert_jaqket.py で実行したとき
    from genre_rules import classify
except ImportError:  # python -m scripts.convert_jaqket で実行したとき
    from scripts.genre_rules import classify

SOURCE = "JAQKET（AI王 〜クイズAI日本一決定戦〜）CC BY-SA 4.0"
_PAREN_RE = re.compile(r"\s*[（(][^）)]*[）)]\s*")


def strip_paren(text: str) -> str:
    """Wikipedia の曖昧さ回避「(〜)」を取り除く。例: 'マーキュリー (惑星)' → 'マーキュリー'"""
    return _PAREN_RE.sub("", text).strip()


def parse_answers(text: str) -> list[str]:
    """TSV の正解欄（'["富士山", "富士"]' のようなリスト、または1つの文字列）を読む。"""
    text = text.strip()
    for loader in (json.loads, ast.literal_eval):
        try:
            value = loader(text)
            if isinstance(value, list):
                return [str(v) for v in value]
            if isinstance(value, str):
                return [value]
        except (ValueError, SyntaxError):
            pass
    return [text]


def read_records(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        text = f.read().strip()
    if ".tsv" in path.name:
        for i, line in enumerate(text.splitlines()):
            cols = line.split("\t")
            if len(cols) < 2 or (i == 0 and cols[0].strip().lower() == "question"):
                continue
            yield {"qid": f"{path.name.split('.')[0]}-{i}", "question": cols[0], "answers": parse_answers(cols[1])}
        return
    if text.startswith("["):
        yield from json.loads(text)
        return
    for line in text.splitlines():
        if line.strip():
            yield json.loads(line)


def convert_record(r: dict, index: int) -> dict | None:
    question = (r.get("question") or "").strip()
    answers = list(r.get("answers") or [])
    if r.get("answer_entity"):
        answers.insert(0, r["answer_entity"])
    elif r.get("answer"):
        answers.insert(0, r["answer"])
    answers = [a.strip() for a in answers if isinstance(a, str) and a.strip()]
    if not question or not answers:
        return None
    answer = answers[0]
    aliases: list[str] = []
    for a in answers[1:] + [strip_paren(answer)]:
        if a and a != answer and a not in aliases:
            aliases.append(a)
    return {
        "id": f"jq-{r.get('qid', index)}",
        "genre": classify(question),
        "question": question,
        "answer": answer,
        "aliases": aliases,
        "source": SOURCE,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="JAQKET を早押しクイズの問題形式に変換する")
    ap.add_argument("inputs", type=Path, nargs="+", help="ダウンロードした JAQKET のファイル（dev / test）")
    ap.add_argument("--out", type=Path, default=Path("data/jaqket.json"))
    ap.add_argument("--max-length", type=int, default=120, help="これより長い問題文は除く（文字数）")
    ap.add_argument("--report", action="store_true", help="ジャンルごとの問題数と例を表示する")
    args = ap.parse_args()

    out, seen, skipped = [], set(), 0
    for path in args.inputs:
        for i, r in enumerate(read_records(path)):
            q = convert_record(r, i)
            if q is None or len(q["question"]) > args.max_length or q["id"] in seen:
                skipped += 1
                continue
            seen.add(q["id"])
            out.append(q)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out)} 問を書き出しました（除外 {skipped} 問）→ {args.out}")
    counts: dict[str, list[dict]] = {}
    for q in out:
        counts.setdefault(q["genre"], []).append(q)
    print("ジャンル別の問題数: " + "、".join(f"{g} {len(qs)}" for g, qs in sorted(counts.items(), key=lambda x: -len(x[1]))))
    if args.report:
        for g, qs in sorted(counts.items(), key=lambda x: -len(x[1])):
            print(f"\n[{g}] {len(qs)} 問")
            for q in qs[:5]:
                print(f"  {q['question'][:50]} → {q['answer']}")


if __name__ == "__main__":
    main()
