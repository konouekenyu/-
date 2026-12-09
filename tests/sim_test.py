"""疑似Arduinoと疑似ブラウザでサーバーを通しで動かすテスト。

    python -m tests.sim_test
"""
from __future__ import annotations

import asyncio
import json
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
import websockets

from server.main import ROOT, create_app

PORT = 8765
APP = None


def start_server() -> None:
    cfg = json.loads((ROOT / "server" / "config.json").read_text(encoding="utf-8"))
    cfg.update(char_interval=0.01, wrong_pause=0.2, answer_time=2)
    tmp = Path(tempfile.mkdtemp()) / "config.json"
    tmp.write_text(json.dumps(cfg), encoding="utf-8")
    global APP
    app = APP = create_app([str(ROOT / "data" / "sample_questions.json")], PORT, tmp)
    config = uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")
    threading.Thread(target=uvicorn.Server(config).run, daemon=True).start()
    time.sleep(1.5)


class Client:
    def __init__(self, ws):
        self.ws = ws
        self.state: dict = {}
        self.events: list[dict] = []
        self.task = asyncio.create_task(self._recv())

    async def _recv(self):
        async for raw in self.ws:
            msg = json.loads(raw)
            if msg["type"] == "state":
                self.state = msg
            else:
                self.events.append(msg)

    async def send(self, **msg):
        await self.ws.send(json.dumps(msg, ensure_ascii=False))

    async def wait(self, cond, timeout=5.0, what=""):
        end = time.time() + timeout
        while time.time() < end:
            if self.state and cond(self.state):
                return self.state
            await asyncio.sleep(0.01)
        raise AssertionError(f"待ち時間切れ: {what} / phase={self.state.get('phase')}")


class FakeArduino:
    """Arduino の判定ロジックをまねる（受付中に最初の1人だけ）。"""

    def __init__(self, ws):
        self.ws = ws
        self.allowed: set[int] = set()
        self.armed = False
        self.log: list[dict] = []
        self.task = asyncio.create_task(self._recv())

    async def _recv(self):
        async for raw in self.ws:
            msg = json.loads(raw)
            self.log.append(msg)
            if msg["type"] == "arm":
                self.allowed, self.armed = set(msg["players"]), True
            elif msg["type"] == "reset":
                self.armed = False

    async def press(self, player: int):
        if self.armed and player in self.allowed:
            self.armed = False
            await self.ws.send(json.dumps({"type": "buzz", "player": player}))

    async def host(self):
        await self.ws.send(json.dumps({"type": "host"}))


async def versus_with_arduino():
    async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws/client") as wc, \
               websockets.connect(f"ws://127.0.0.1:{PORT}/ws/arduino") as wa:
        c, a = Client(wc), FakeArduino(wa)
        await c.wait(lambda s: s["arduino"], what="Arduino接続")
        await c.send(type="start", players=3, num=2, names=["たろう", "はなこ", ""])
        s = await c.wait(lambda s: s["phase"] == "reading" and s["pos"] >= 5, what="文字送り")
        assert [p["name"] for p in s["players"]] == ["たろう", "はなこ", "プレイヤー3"]
        assert a.allowed == {1, 2, 3}
        await a.press(1)
        await a.press(2)                        # 2番目は Arduino 側で無視される
        s = await c.wait(lambda s: s["phase"] == "answering", what="解答中")
        assert s["buzzer"] == 1
        pos_at_buzz = s["pos"]
        await asyncio.sleep(0.1)
        assert c.state["pos"] == pos_at_buzz, "解答中は文字送りが止まる"
        await c.send(type="answer", text="ぜったいちがうこたえ")
        s = await c.wait(lambda s: s["phase"] == "judged", what="不正解")
        assert s["players"][0]["score"] == 0 and s["players"][0]["locked"]   # 不正解でも減点なし
        assert {"type": "judge", "correct": False} in a.log
        s = await c.wait(lambda s: s["phase"] == "reading", what="再開")
        assert a.allowed == {2, 3}, "不正解の人は押せない"
        await a.press(2)
        await c.wait(lambda s: s["phase"] == "answering" and s["buzzer"] == 2, what="2人目")
        # 正解をそのまま入力（サーバー内部から取得）
        game = APP.state.game
        await c.send(type="answer", text=game.q["reading"])     # 読み（ひらがな）でも正解
        s = await c.wait(lambda s: s["phase"] == "revealed", what="正解")
        assert s["answer"] == game.q["answer"]
        assert s["players"][1]["score"] in (10, 15)
        # 正解表示のまま待っても自動で進まない
        await asyncio.sleep(0.5)
        assert c.state["phase"] == "revealed" and c.state["idx"] == 0
        await a.host()
        s = await c.wait(lambda s: s["phase"] == "reading" and s["idx"] == 1, what="次の問題")
        # 2問目: 最後まで表示されても自動では進まない
        s = await c.wait(lambda s: s["pos"] == s["length"], what="全文表示")
        await asyncio.sleep(0.5)
        assert c.state["phase"] == "reading"
        await a.host()                                          # 1回目: 正解表示
        s = await c.wait(lambda s: s["phase"] == "revealed", what="正解表示")
        assert s["answer"]
        await a.host()                                          # 2回目: 最終問題なので終了
        s = await c.wait(lambda s: s["phase"] == "finished", what="終了")
        assert len(s["history"]) == 2
        print("OK 対戦モード（Arduinoあり）", [(p["name"], p["score"]) for p in s["players"]])
        c.task.cancel(); a.task.cancel()


async def override_and_timeout():
    async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws/client") as wc:
        c = Client(wc)
        await c.send(type="start", players=2, num=1)
        await c.wait(lambda s: s["phase"] == "reading" and s["pos"] > 2)
        await c.send(type="sim_buzz", player=2)
        await c.wait(lambda s: s["phase"] == "answering")
        s = await c.wait(lambda s: s["phase"] == "judged", timeout=4, what="時間切れ")
        assert s["last_result"]["timeout"] and s["players"][1]["score"] == 0
        await c.send(type="override", correct=True)
        s = await c.wait(lambda s: s["phase"] == "revealed", what="判定修正")
        assert s["players"][1]["score"] in (10, 15)
        await c.send(type="override", correct=False)
        s = await c.wait(lambda s: s["players"][1]["score"] == 0 and s["last_result"]["correct"] is False, what="判定修正（戻す）")
        await c.send(type="to_lobby")
        await c.wait(lambda s: s["phase"] == "lobby")
        print("OK 時間切れ・判定修正・タイトルに戻る")
        c.task.cancel()


async def versus_without_arduino():
    """Arduino が無いときは画面のシミュレーターで早押しできる（最初の1人だけ）。"""
    async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws/client") as wc:
        c = Client(wc)
        await c.wait(lambda s: not s["arduino"], what="Arduinoなし")
        await c.send(type="start", players=4, num=3)
        s = await c.wait(lambda s: s["phase"] == "reading" and s["pos"] > 3)
        assert len(s["players"]) == 4 and "mode" not in s and "ai" not in s
        await c.send(type="sim_buzz", player=3)
        await c.send(type="sim_buzz", player=4)          # 2番目は無視される
        s = await c.wait(lambda s: s["phase"] == "answering", what="解答中")
        assert s["buzzer"] == 3
        await c.send(type="answer", text=APP.state.game.q["answer"])
        await c.wait(lambda s: s["phase"] == "revealed", what="正解")
        for _ in range(3):                               # 残りは司会者ボタンだけで進める
            await c.send(type="host")
            await asyncio.sleep(0.05)
            if c.state["phase"] == "reading":
                await c.send(type="host")
                await c.wait(lambda s: s["phase"] == "revealed")
        s = await c.wait(lambda s: s["phase"] == "finished", what="終了")
        assert s["players"][2]["score"] in (10, 15)
        print("OK 対戦モード（Arduinoなし・シミュレーター）", [(p["name"], p["score"]) for p in s["players"]])
        c.task.cancel()


async def run_all():
    await versus_with_arduino()
    await versus_without_arduino()
    await override_and_timeout()


if __name__ == "__main__":
    start_server()
    import server.main as m  # noqa
    asyncio.run(run_all())
