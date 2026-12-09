# Hayaoshi AI 早押しクイズ

Arduino UNO R4 WiFi の早押しボタンと Web ブラウザで遊ぶ、2〜4人のプレイヤーどうしの早押しクイズです。
（機械学習を使った AI対戦モードは、2026年12月2日の仕様変更で一旦外しました。）

問題文が1文字ずつ表示され、早押しした人が答えを**文字で入力**します。
問題文が最後まで出ても自動では進まず、**司会者ボタン**で正解の表示と次の問題への移動を行います。

問題は、日本語のクイズデータセット **JAQKET**（AI王 〜クイズAI日本一決定戦〜）を使います（CC BY-SA 4.0）。

## フォルダ構成

```
arduino/hayaoshi/   Arduino UNO R4 WiFi のスケッチ
server/             Mac で動かすサーバー（Python / FastAPI）
  main.py           起動・WebSocket の受け口
  game.py           ゲーム進行
  judge.py          正誤判定（表記ゆれ・読み・別解）
  config.json       文字送りの速さ、制限時間、得点
web/                ブラウザの画面（メイン画面・スマホ回答パッド）
data/               問題データ（JAQKET を変換して置く。動作確認用のサンプル 20 問つき）
tests/              自動テスト（疑似 Arduino でゲームを通しで動かす）
docs/ai-log/        生成AIとの対話履歴
scripts/            JAQKET の変換、GitHub の Issue をまとめて作るスクリプト
```

## 1. Mac でサーバーを動かす

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m server.main
```

`data/jaqket.json` があればそれを出題に使い、無ければサンプル問題 20 問を使います（JAQKET の準備は下の「2. 問題（JAQKET）の準備」）。

ブラウザで http://localhost:8000 を開きます。
起動時のログに出る `スマホからは http://192.168.x.x:8000` が、スマホや Arduino からつなぐアドレスです。

### Arduino が無くても遊べる（シミュレーター）

Arduino が接続されていないときは、画面下の「シミュレーター」かキーボードで操作できます。

| キー | 動作 |
| --- | --- |
| 1〜4 | プレイヤー1〜4の早押し |
| Space | 司会者ボタン |

画面の「司会者ボタン」は、Arduino があるときも予備として使えます。

### スマホ回答パッド

スマホで `http://(MacのIP):8000/#pad` を開き、自分のプレイヤー番号を選びます。

- 自分が押したときに解答欄が開き、スマホから答えを入力できる
- 押したときと正誤が出たときに振動する（Android の Chrome。iPhone の Safari は振動に非対応）
- Arduino が無いときは、画面の大きなボタンで早押しできる

## 2. 問題（JAQKET）の準備

1. 次の3つのファイルをブラウザで開いて保存する（AI王 公式配布、CC BY-SA 4.0。`data/raw/` に置くとよい）
   - https://jaqket.s3.ap-northeast-1.amazonaws.com/data/aio_02/qas/aio_01_dev.tsv
   - https://jaqket.s3.ap-northeast-1.amazonaws.com/data/aio_02/qas/aio_01_test.tsv
   - https://jaqket.s3.ap-northeast-1.amazonaws.com/data/aio_02/qas/aio_01_unused.tsv
2. train は学術利用のみのライセンスなので使わない（[AI王の公式ページ](https://sites.google.com/view/project-aio/dataset)）
3. このゲームの形式に変換する

```bash
python scripts/convert_jaqket.py data/raw/aio_01_dev.tsv data/raw/aio_01_test.tsv data/raw/aio_01_unused.tsv --out data/jaqket.json
```

4. サーバーを起動し直す。ログに `問題データ: .../data/jaqket.json` と出れば JAQKET から出題されている

- 公式の TSV のほか、JAQKET v1（`answer_entity` を持つ形式）と v2（`answers` に正解と別解を持つ形式）の JSON も読めます
- 正解の「マーキュリー (惑星)」のような曖昧さ回避の括弧は、括弧なしの形も別解として扱います
- 問題文が 120 文字を超える問題は除きます（`--max-length` で変更可）
- ジャンルはすべて「JAQKET」になります
- `data/jaqket.json` は GitHub に上げません（`.gitignore` に入れてあります）。出典は画面の下に自動で表示されます

## 3. Arduino の準備

### 配線

| 部品 | ピン |
| --- | --- |
| 早押しボタン P1〜P4（タクトスイッチ可） | D2〜D5（もう片方は GND。4本足は対角線の2本を使う） |
| LED P1〜P4（470Ω の抵抗を通す。足の長いほうをピン側に） | D6〜D9 |
| 司会者ボタン | D11（もう片方は GND） |

ボタンは内部プルアップを使うので、抵抗は不要です。

効果音（早押し・正解・不正解など）は Arduino ではなく、メイン画面を開いている Mac のスピーカーから出します。画面右上の「効果音」で入り・切りできます。ブラウザの決まりで、画面を一度クリックするまで音は出ないので、タイトル画面の「スタート」を押してから始めてください。

### 書き込み

1. Arduino IDE で「Arduino UNO R4 Boards」をボードマネージャから入れる
2. ライブラリマネージャで **ArduinoHttpClient** と **ArduinoJson**（v7）を入れる
3. `arduino/hayaoshi/arduino_secrets.h.example` を `arduino_secrets.h` という名前でコピーし、Wi-Fi と Mac の IP アドレスを書く
4. `arduino/hayaoshi/hayaoshi.ino` を書き込み、シリアルモニタ（115200）で「サーバー接続 OK」を確認する

Web 画面右上の「Arduino」が緑になれば接続できています。

> **Wi-Fi について**：通信には大学の Wi-Fi を使います（授業で Arduino から接続できることを確認済み）。Mac と Arduino を同じ Wi-Fi につなぎ、サーバー起動時に表示される Mac の IP アドレスを `arduino_secrets.h` の `SERVER_HOST` に書きます。IP アドレスはつなぎ直すと変わることがあるので、使う前に毎回確認してください。つながらないときの予備として、スマホのテザリング（2.4GHz）に切り替えられるようにしておくと安心です。

## 4. テスト

```bash
python -m tests.test_judge     # 正誤判定
python -m tests.sim_test       # 疑似 Arduino と疑似ブラウザで、ゲームを通しで動かす
```

## 通信メッセージ（WebSocket / JSON）

**Arduino ⇄ サーバー**（`/ws/arduino`）

| type | 向き | 例 | 意味 |
| --- | --- | --- | --- |
| `arm` | サーバー → Arduino | `{"type":"arm","players":[1,2]}` | 受付開始。押せる人 |
| `judge` | サーバー → Arduino | `{"type":"judge","correct":true}` | 正誤（LED マトリクスに ○× を表示） |
| `reset` | サーバー → Arduino | `{"type":"reset"}` | LED を消して受付停止 |
| `buzz` | Arduino → サーバー | `{"type":"buzz","player":2}` | 最初に押した人 |
| `host` | Arduino → サーバー | `{"type":"host"}` | 司会者ボタン |

**ブラウザ ⇄ サーバー**（`/ws/client`）

- サーバーからは、状態が変わるたびにゲームの状態全体を `state` として送ります。ほかに、効果音や振動のきっかけとして `question` `buzz` `judge` `reveal` を送ります。
- ブラウザからは `start` `answer` `override`（判定の修正）`host` `sim_buzz` `to_lobby` を送ります。

## 自分で問題を足す

`data/sample_questions.json` と同じ形式の JSON を作り、`python -m server.main --data data/jaqket.json data/my_questions.json` のように並べて読み込みます。
1問は `question`（問題文）、`answer`（正解）、`aliases`（別解）、`reading`（正解の読み）、`genre`（ジャンル）、`source`（出典）を持ちます。

## ゲームのルール（`server/config.json` で変更可）

- 問題文は1文字 0.15 秒で表示する。早押しすると表示が止まる
- 解答の制限時間は 15 秒
- 得点：正解 +10 点（問題文の前半で正解すると +5 点）。不正解・時間切れでも減点はなく、最後に得点が一番高い人が勝ち
- 不正解の人はその問題では押せなくなり、続きの表示が再開する
- 司会者ボタン：正解が出ていなければ1回目で正解を表示、正解の表示中なら次の問題へ進む
