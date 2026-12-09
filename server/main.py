"""Mac で動かすサーバー（早押しクイズ：プレイヤーどうしの対戦）。

起動例（リポジトリのいちばん上のフォルダで）:
    python -m server.main
    python -m server.main --data data/my_questions.json   # 自分で作った問題を使う
    （data/jaqket.json があれば自動でそれを使い、無ければサンプル問題を使う）

WebSocket:
    /ws/arduino : Arduino UNO R4 WiFi がつなぐ
    /ws/client  : ブラウザ（Mac・スマホ）がつなぐ
"""
from __future__ import annotations

import argparse
import json
import logging
import socket
from pathlib import Path

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from .game import Game
from .questions import load_questions

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("hayaoshi")


def lan_ip() -> str:
    """同じ Wi-Fi のスマホや Arduino からつなぐときの Mac の IP アドレス。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))   # 実際には送信しない
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class Hub:
    """Arduino（1台）とブラウザ（複数）への送信をまとめる。"""

    def __init__(self) -> None:
        self.arduino: WebSocket | None = None
        self.clients: set[WebSocket] = set()

    def arduino_connected(self) -> bool:
        return self.arduino is not None

    async def send_arduino(self, msg: dict) -> None:
        ws = self.arduino
        if ws is None:
            return
        try:
            await ws.send_text(json.dumps(msg))
            log.info("→ Arduino %s", msg)
        except Exception:
            log.warning("Arduino への送信に失敗しました")

    async def broadcast(self, msg: dict) -> None:
        data = json.dumps(msg, ensure_ascii=False)
        for ws in list(self.clients):
            try:
                await ws.send_text(data)
            except Exception:
                self.clients.discard(ws)


def create_app(data_paths: list[str] | None = None,
               port: int = 8000, config_path: Path | None = None) -> FastAPI:
    cfg = json.loads((config_path or ROOT / "server" / "config.json").read_text(encoding="utf-8"))
    if not data_paths:
        jaqket = ROOT / "data" / "jaqket.json"
        data_paths = [jaqket if jaqket.exists() else ROOT / "data" / "sample_questions.json"]
    questions = load_questions(data_paths)
    log.info("問題データ: %s", ", ".join(str(p) for p in data_paths))
    hub = Hub()
    server_url = f"http://{lan_ip()}:{port}"
    game = Game(cfg, questions, hub.send_arduino, hub.broadcast, hub.arduino_connected,
                extra_state=lambda: {"server_url": server_url})
    log.info("問題 %d 問 / スマホからは %s", len(questions), server_url)

    app = FastAPI(title="Hayaoshi")
    app.state.game = game
    app.state.hub = hub

    @app.websocket("/ws/arduino")
    async def ws_arduino(ws: WebSocket):
        await ws.accept()
        if hub.arduino is not None:
            try:
                await hub.arduino.close()
            except Exception:
                pass
        hub.arduino = ws
        log.info("Arduino が接続しました")
        await game.on_arduino_connected()
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                log.info("← Arduino %s", msg)
                kind = msg.get("type")
                if kind == "buzz":
                    await game.on_buzz(int(msg.get("player", -1)))
                elif kind == "host":
                    await game.host()
        except WebSocketDisconnect:
            pass
        finally:
            if hub.arduino is ws:
                hub.arduino = None
                log.info("Arduino が切断されました")
                await game.push_state()

    @app.websocket("/ws/client")
    async def ws_client(ws: WebSocket):
        await ws.accept()
        hub.clients.add(ws)
        await ws.send_text(json.dumps(game.snapshot(), ensure_ascii=False))
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                kind = msg.get("type")
                if kind == "start":
                    await game.start(msg)
                elif kind == "answer":
                    await game.answer(str(msg.get("text", ""))[:100])
                elif kind == "override":
                    await game.override(bool(msg.get("correct")))
                elif kind == "host":            # 画面上の「司会者ボタン」（Arduino が無いときの代わり）
                    await game.host()
                elif kind == "sim_buzz":        # 画面上の早押しボタン（Arduino が無いときだけ有効）
                    await game.request_buzz(int(msg.get("player", -1)))
                elif kind == "to_lobby":
                    await game.to_lobby()
                elif kind == "sync":
                    await ws.send_text(json.dumps(game.snapshot(), ensure_ascii=False))
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)

    @app.middleware("http")
    async def no_cache(request, call_next):
        # 画面のファイルをブラウザに保存させない（古いバージョンの画面が表示されないように）
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="早押しクイズ Hayaoshi サーバー")
    parser.add_argument("--data", nargs="+", help="問題データ（JSON / JSONL）。省略時はサンプル問題")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    app = create_app(args.data, args.port)
    # Arduino 側のライブラリが ping に応答できない場合に切断されないよう、サーバーからの ping は送らない
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning", ws_ping_interval=None)


if __name__ == "__main__":
    main()
