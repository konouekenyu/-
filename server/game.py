"""ゲーム進行（プレイヤーどうしの対戦）。

状態（phase）:
  lobby     : タイトル画面
  reading   : 問題文を1文字ずつ表示中（早押し受付中）
  answering : 早押しした人が解答を入力中
  judged    : 不正解を表示中（少し待ってから reading に戻る）
  revealed  : 正解を表示中（司会者ボタンで次の問題へ）
  finished  : 全問終了

プレイヤー番号は 1〜4。
「誰が最初に押したか」は Arduino が判定する。Arduino が接続されていないときだけ、
サーバー内の仮の判定（シミュレーター）で同じことをする。
"""
from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable

from . import judge
from .questions import pick


class Game:
    def __init__(self, cfg: dict, questions: list[dict],
                 send_arduino: Callable[[dict], Awaitable[None]],
                 broadcast: Callable[[dict], Awaitable[None]],
                 arduino_connected: Callable[[], bool],
                 extra_state: Callable[[], dict] | None = None):
        self.cfg = cfg
        self.all_questions = questions
        self._send_arduino = send_arduino
        self._broadcast = broadcast
        self.arduino_connected = arduino_connected
        self.extra_state = extra_state or (lambda: {})

        self.phase = "lobby"
        self.names: dict[int, str] = {}
        self.scores: dict[int, int] = {}
        self.genre = "all"
        self.questions: list[dict] = []
        self.idx = 0
        self.pos = 0
        self.locked: set[int] = set()
        self.armed_players: set[int] = set()   # シミュレーター用の受付状態
        self.buzzer: int | None = None
        self.buzz_pos = 0
        self.deadline = 0.0
        self.answer_shown = False
        self.last_result: dict | None = None
        self.history: list[dict] = []

        self._gen = 0                     # 問題が変わるたびに増やし、古いタスクを無効にする
        self._tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------ 便利関数
    @property
    def q(self) -> dict:
        return self.questions[self.idx]

    @property
    def players(self) -> list[int]:
        return list(self.names.keys())

    @property
    def text(self) -> str:
        return self.q["question"]

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _cancel_all(self) -> None:
        self._gen += 1
        current = asyncio.current_task()
        for t in list(self._tasks):
            if t is not current:          # 自分自身（この処理を呼んだタスク）は止めない
                t.cancel()
        self._tasks.clear()

    async def send_arduino(self, msg: dict) -> None:
        await self._send_arduino(msg)

    # ------------------------------------------------------------ 状態の送信
    def snapshot(self) -> dict:
        s: dict = {
            "type": "state",
            "phase": self.phase,
            "genre": self.genre,
            "players": [
                {"id": p, "name": self.names[p], "score": self.scores.get(p, 0),
                 "locked": p in self.locked}
                for p in self.players
            ],
            "arduino": self.arduino_connected(),
            "answer_time": self.cfg["answer_time"],
            "genres": sorted({q["genre"] for q in self.all_questions}),
            "question_count": len(self.all_questions),
            "credits": sorted({q["source"] for q in self.all_questions if q.get("source")}),
        }
        if self.phase != "lobby" and self.questions:
            s.update({
                "idx": self.idx,
                "total": len(self.questions),
                "question_genre": self.q.get("genre"),
                "text": self.text[: self.pos],
                "pos": self.pos,
                "length": len(self.text),
                "buzzer": self.buzzer,
                "remaining": max(0.0, self.deadline - time.monotonic()) if self.phase == "answering" else None,
                "last_result": self.last_result if self.last_result and self.last_result["idx"] == self.idx else None,
                "answer": self.q["answer"] if (self.answer_shown or self.phase == "finished") else None,
            })
        if self.phase == "finished":
            s["history"] = self.history
        s.update(self.extra_state())
        return s

    async def push_state(self) -> None:
        await self._broadcast(self.snapshot())

    # ------------------------------------------------------------ ゲーム開始・終了
    async def start(self, settings: dict) -> None:
        self._cancel_all()
        names = settings.get("names") or []
        n = max(2, min(4, int(settings.get("players", 2))))
        self.names = {i: (names[i - 1] if len(names) >= i and names[i - 1] else f"プレイヤー{i}")
                      for i in range(1, n + 1)}
        self.scores = {p: 0 for p in self.names}
        self.genre = settings.get("genre", "all")
        num = int(settings.get("num", self.cfg["questions_per_game"]))
        self.questions = pick(self.all_questions, num, self.genre)
        self.idx = 0
        self.history = []
        await self._start_question()

    async def to_lobby(self) -> None:
        self._cancel_all()
        self.phase = "lobby"
        self.armed_players = set()
        await self.send_arduino({"type": "reset"})
        await self.push_state()

    async def _finish(self) -> None:
        self._cancel_all()
        self.phase = "finished"
        self.armed_players = set()
        await self.send_arduino({"type": "reset"})
        await self.push_state()

    # ------------------------------------------------------------ 1問の流れ
    async def _start_question(self) -> None:
        self._cancel_all()
        self.phase = "reading"
        self.pos = 0
        self.locked = set()
        self.buzzer = None
        self.answer_shown = False
        self.last_result = None
        self.history.append({"idx": self.idx, "question": self.text, "answer": self.q["answer"],
                             "length": len(self.text), "buzzes": []})
        await self._broadcast({"type": "question", "idx": self.idx, "total": len(self.questions),
                               "length": len(self.text)})
        await self._arm()
        await self.push_state()
        self._spawn(self._reveal_loop(self._gen))

    async def _arm(self) -> None:
        allowed = [p for p in self.players if p not in self.locked]
        self.armed_players = set(allowed)
        await self.send_arduino({"type": "arm", "players": allowed})

    async def _reveal_loop(self, gen: int) -> None:
        interval = self.cfg["char_interval"]
        while self.pos < len(self.text):
            await asyncio.sleep(interval)
            if gen != self._gen or self.phase != "reading":
                return
            self.pos += 1
            await self.push_state()
        # 最後まで表示したら自動では進まず、押す人を待ち続ける（司会者ボタンで進む）

    # ------------------------------------------------------------ 早押し
    async def request_buzz(self, player: int) -> None:
        """Arduino が無いときの仮の判定（最初に届いた1人だけを受け付ける）。"""
        if self.arduino_connected():
            return
        if player not in self.armed_players:
            return
        self.armed_players = set()
        await self.on_buzz(player)

    async def on_buzz(self, player: int) -> None:
        """Arduino から「最初に押した人」が届いたとき。"""
        if self.phase != "reading" or player not in self.names or player in self.locked:
            return
        self._cancel_all()               # 文字送りを止める
        self.phase = "answering"
        self.buzzer = player
        self.buzz_pos = self.pos
        self.armed_players = set()
        self.deadline = time.monotonic() + self.cfg["answer_time"]
        await self._broadcast({"type": "buzz", "player": player, "pos": self.pos})
        self._spawn(self._answer_timer(self._gen))
        await self.push_state()

    async def _answer_timer(self, gen: int) -> None:
        await asyncio.sleep(self.cfg["answer_time"])
        if gen == self._gen and self.phase == "answering":
            await self._judge(self.buzzer, "", timeout=True)

    async def answer(self, text: str) -> None:
        if self.phase != "answering" or self.buzzer is None:
            return
        await self._judge(self.buzzer, text)

    # ------------------------------------------------------------ 正誤判定
    def _points(self, correct: bool, pos: int) -> int:
        """正解だけ得点が入る。不正解・時間切れは 0 点（減点なし）。"""
        sc = self.cfg["score"]
        if not correct:
            return 0
        bonus = sc["early_bonus"] if pos <= len(self.text) / 2 else 0
        return sc["correct"] + bonus

    async def _judge(self, player: int, text: str, timeout: bool = False) -> None:
        if self.phase != "answering":
            return
        self._cancel_all()
        q = self.q
        correct = (not timeout) and judge.is_correct(text, q["answer"], q.get("aliases"), q.get("reading"))
        points = self._points(correct, self.buzz_pos)
        self.scores[player] += points
        self.last_result = {"idx": self.idx, "player": player, "text": text, "correct": correct,
                            "timeout": timeout, "points": points, "pos": self.buzz_pos}
        self.history[-1]["buzzes"].append({"player": player, "pos": self.buzz_pos, "correct": correct})
        self.phase = "revealed" if correct else "judged"
        if correct:
            self.answer_shown = True
        else:
            self.locked.add(player)
        await self.send_arduino({"type": "judge", "correct": correct})
        await self._broadcast({"type": "judge", "player": player, "correct": correct, "text": text})
        if correct:
            await self._broadcast({"type": "reveal", "answer": q["answer"]})
        else:
            self._spawn(self._resume_after_wrong(self._gen))
        await self.push_state()

    async def _resume_after_wrong(self, gen: int) -> None:
        await asyncio.sleep(self.cfg["wrong_pause"])
        if gen != self._gen or self.phase != "judged":
            return
        self.phase = "reading"
        self.buzzer = None
        await self._arm()
        await self.push_state()
        self._spawn(self._reveal_loop(self._gen))

    async def override(self, correct: bool) -> None:
        """司会者による判定の修正。"""
        lr = self.last_result
        if not lr or lr["idx"] != self.idx or lr["correct"] == correct:
            return
        if self.phase not in ("judged", "reading", "revealed"):
            return
        player = lr["player"]
        self.scores[player] -= lr["points"]
        lr["correct"] = correct
        lr["points"] = self._points(correct, lr["pos"])
        lr["overridden"] = True
        self.scores[player] += lr["points"]
        for b in reversed(self.history[-1]["buzzes"]):
            if b["player"] == player:
                b["correct"] = correct
                break
        self._cancel_all()
        if correct:
            self.locked.discard(player)
            self.phase = "revealed"
            self.answer_shown = True
            self.armed_players = set()
            await self.send_arduino({"type": "judge", "correct": True})
            await self._broadcast({"type": "reveal", "answer": self.q["answer"]})
        else:
            self.locked.add(player)
            self.answer_shown = False
            self.phase = "judged"
            await self.send_arduino({"type": "judge", "correct": False})
            self._spawn(self._resume_after_wrong(self._gen))
        await self.push_state()

    # ------------------------------------------------------------ 司会者ボタン
    async def host(self) -> None:
        """誰も正解していなければ1回目で正解を表示、正解表示中なら次の問題へ。"""
        if self.phase in ("reading", "judged"):
            self._cancel_all()
            self.phase = "revealed"
            self.answer_shown = True
            self.buzzer = None
            self.armed_players = set()
            await self.send_arduino({"type": "reset"})
            await self._broadcast({"type": "reveal", "answer": self.q["answer"]})
            await self.push_state()
        elif self.phase == "revealed":
            if self.idx + 1 >= len(self.questions):
                await self._finish()
            else:
                self.idx += 1
                await self._start_question()
        # answering / lobby / finished では何もしない

    # ------------------------------------------------------------ Arduino の接続
    async def on_arduino_connected(self) -> None:
        if self.phase == "reading":
            await self._arm()
        else:
            await self.send_arduino({"type": "reset"})
        await self.push_state()
