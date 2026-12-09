# Hayaoshi 早押しクイズ

Arduino UNO R4 WiFi の早押しボタンと Web ブラウザで遊ぶ、2〜4人用の早押しクイズです。
問題文が1文字ずつ表示され、わかった人がボタンを押して答えを入力します。問題は日本語のクイズデータセット JAQKET から、ジャンルを選んで出題できます。

| タイトル画面 | 回答画面 |
| --- | --- |
| ![タイトル画面。人数、名前、ジャンル、問題数を選ぶ](docs/images/title.png) | ![回答画面。問題文が途中まで表示され、早押しした人が答えを入力している](docs/images/answer.png) |

## 主な機能

- **早押しの判定は Arduino**：受付中に最初に押した1人だけを記録します。通信の遅れで順番が入れ替わりません
- **問題文を1文字ずつ表示**：押した時点で止まり、押した人の解答欄が開きます
- **入力式の解答と自動判定**：全角・半角、ひらがな・カタカナ、漢字の読み、別解をそろえてから正解と比べます。誤判定は司会者が画面で直せます
- **司会者ボタンで進行**：問題文が最後まで出ても自動では進まず、司会者ボタンで正解の表示と次の問題への移動を行います
- **JAQKET の約4,600問から出題**：問題文のキーワードで10ジャンルに分けてあり、ジャンルを選んで遊べます
- **スマホを回答パッドに**：自分が押したときにスマホから答えを入力できます
- **Arduino が無くても遊べる**：キーボードの 1〜4 で早押し、Space で司会者ボタンになります

## システム構成

```mermaid
flowchart LR
    A["Arduino UNO R4 WiFi<br>タクトスイッチ・LED・LEDマトリクス<br>最初に押した1人を判定"]
    S["Mac サーバー<br>Python / FastAPI<br>出題・正誤判定・得点"]
    B["Web ブラウザ<br>Mac・スマホ<br>問題文・解答の入力・得点"]
    A <-->|"Wi-Fi<br>WebSocket / JSON"| S
    S <-->|"WebSocket"| B
```

## 必要なもの

**ハードウェア**

| 部品 | 数 | 用途 |
| --- | --- | --- |
| Arduino UNO R4 WiFi | 1 | 早押しの判定と通信。内蔵の LED マトリクスに押した人の番号や ○× を表示 |
| タクトスイッチ（12mm 角・キャップ付きがおすすめ） | 5 | 早押しボタン 4 個、司会者ボタン 1 個 |
| LED（5mm、赤・黄・緑など） | 4 | 押した人のボタンを光らせる |
| 抵抗 470Ω | 4 | LED 用（UNO R4 のピンは 8mA までなので、220Ω ではなく 470Ω） |
| ブレッドボード、ジャンパー線（30cm 前後） | 一式 | 配線 |

**ソフトウェア**

- Python 3.10 以上（`requirements.txt`：FastAPI、uvicorn、pykakasi）
- Arduino IDE、ボードパッケージ「Arduino UNO R4 Boards」、ライブラリ「ArduinoHttpClient」「ArduinoJson（v7）」
- Web ブラウザ（Chrome 推奨）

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
scripts/            JAQKET の変換、ジャンル分けのルール、GitHub の Issue 作成
tests/              自動テスト（疑似 Arduino でゲームを通しで動かす）
docs/ai-log/        生成AIとの対話履歴
docs/images/        README の画像
```

## 使い方

### 1. サーバーを動かす（Mac）

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m server.main
```

ブラウザで http://localhost:8000 を開きます。
起動時のログに出る `スマホからは http://192.168.x.x:8000` が、スマホや Arduino からつなぐアドレスです。

`data/jaqket.json` があればそれを出題に使い、無ければサンプル問題 20 問を使います。

### 2. 問題（JAQKET）を準備する

1. 次の3つのファイルをブラウザで開いて保存し、`data/raw/` に置く（AI王 公式配布、CC BY-SA 4.0）
   - https://jaqket.s3.ap-northeast-1.amazonaws.com/data/aio_02/qas/aio_01_dev.tsv
   - https://jaqket.s3.ap-northeast-1.amazonaws.com/data/aio_02/qas/aio_01_test.tsv
   - https://jaqket.s3.ap-northeast-1.amazonaws.com/data/aio_02/qas/aio_01_unused.tsv
2. このゲームの形式に変換する。ジャンルもこのとき自動で付く

```bash
python scripts/convert_jaqket.py data/raw/aio_01_dev.tsv data/raw/aio_01_test.tsv data/raw/aio_01_unused.tsv --out data/jaqket.json
```

3. サーバーを起動し直す。ログに `問題データ: .../data/jaqket.json` と出れば JAQKET から出題される

補足：
- train は学術利用のみのライセンスなので使いません（[AI王の公式ページ](https://sites.google.com/view/project-aio/dataset)）
- 正解の「マーキュリー (惑星)」のような括弧付きの答えは、括弧を外した形も正解にします
- 問題文が 120 文字を超える問題は除きます（`--max-length` で変更可）
- `data/raw/` と `data/jaqket.json` は GitHub に上げません（`.gitignore` に入れてあります）

**ジャンル分け**：`scripts/genre_rules.py` のキーワードで、スポーツ・芸能・エンタメ・文学・言葉・歴史・地理・科学・自然・生活・文化・芸術・音楽・社会・政治・その他 に分けます。機械学習は使っていません。キーワードを変えたら、上の変換コマンドに `--report` を付けて実行すると、ジャンルごとの問題数と例を確認できます。

### 3. Arduino を準備する

**配線**

| 部品 | ピン |
| --- | --- |
| 早押しボタン P1〜P4 | D2〜D5（もう片方は GND。4本足は対角線の2本を使う） |
| LED P1〜P4 | D6〜D9 → 470Ω → LED の長い足、短い足 → GND |
| 司会者ボタン | D11（もう片方は GND） |

ボタンは内部プルアップを使うので、抵抗は不要です。効果音は Arduino ではなく、メイン画面を開いている Mac のスピーカーから出します。

**書き込み**

1. Arduino IDE で「Arduino UNO R4 Boards」をボードマネージャから入れる
2. ライブラリマネージャで **ArduinoHttpClient** と **ArduinoJson**（v7）を入れる
3. `arduino/hayaoshi/arduino_secrets.h.example` を `arduino_secrets.h` という名前でコピーし、Wi-Fi と Mac の IP アドレス（`SERVER_HOST`）を書く
4. `arduino/hayaoshi/hayaoshi.ino` を書き込む。起動時に LED が4つ順番に光り、シリアルモニタ（115200）に「サーバー接続 OK」と出れば成功

Web 画面右上の「Arduino」が緑になれば接続できています。Mac と Arduino は同じ Wi-Fi（2.4GHz）につなぎます。IP アドレスはつなぎ直すと変わることがあるので、使う前に確認してください。

### Arduino が無いとき（シミュレーター）

| キー | 動作 |
| --- | --- |
| 1〜4 | プレイヤー1〜4の早押し |
| Space | 司会者ボタン |

画面下の「シミュレーター・司会者ボタン（画面）」からも操作できます。

### スマホ回答パッド

スマホで `http://(MacのIP):8000/#pad` を開き、自分のプレイヤー番号を選びます。自分が押したときに解答欄が開きます（Android の Chrome では振動でも知らせます）。

## ゲームのルール

`server/config.json` で変更できます。

- 1ゲームは 5〜20 問（タイトル画面で選ぶ）。問題文は1文字 0.15 秒で表示する
- 早押しすると表示が止まり、押した人が 15 秒以内に答えを入力する
- 正解 +10 点。問題文が半分まで表示されたところまでに押して正解すると、さらに +5 点
- 不正解・時間切れでも減点はない。その人はその問題では押せなくなり、1.5 秒後に続きの表示が再開して、残りの人がもう一度早押しする（2番目に押した人に回答権が移るわけではない）
- 司会者ボタン：正解が出ていなければ1回目で正解を表示、正解の表示中なら次の問題へ進む
- 全問終了後、得点が一番高い人が勝ち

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

- サーバーからは、状態が変わるたびにゲームの状態全体を `state` として送ります。ほかに、効果音や振動のきっかけとして `question` `buzz` `judge` `reveal` を送ります
- ブラウザからは `start` `answer` `override`（判定の修正）`host` `sim_buzz` `to_lobby` を送ります

## テスト

```bash
python -m tests.test_judge     # 正誤判定
python -m tests.sim_test       # 疑似 Arduino と疑似ブラウザで、ゲームを通しで動かす
```

## 自分で問題を足す

`data/sample_questions.json` と同じ形式の JSON を作り、`python -m server.main --data data/jaqket.json data/my_questions.json` のように並べて読み込みます。
1問は `question`（問題文）、`answer`（正解）、`aliases`（別解）、`reading`（正解の読み）、`genre`（ジャンル）、`source`（出典）を持ちます。

## 今後の課題

- Arduino の実機での動作確認（配線、ジャンパー線の長さ）
- 司会者ボタンを1回押したのに2回と判定されないようにする（連続押しの無視）
- 入力の手間を減らすため、口頭で答えて司会者が ○× で判定する方式の追加
- JAQKET には別解が無いため、表記の違い（「サスケ」と「SASUKE」など）が不正解になることがある
- キーワードによるジャンル分けには間違いが混ざる

## 開発の進め方

- 作業は Issue に分け、GitHub Projects のカンバン（Todo / In Progress / Done）で管理しています：[GitHub Projects のリンクを入れる]
- 最初の Issue は `bash scripts/create_issues.sh` でまとめて作れます（gh CLI が必要）

## 生成AIの利用

このプロジェクトの仕様の検討、プログラム、資料の作成に、生成AI（Claude）を使っています。対話履歴は [`docs/ai-log/`](docs/ai-log/) にまとめています。

## ライセンスと出典

- ソースコード：[ライセンスを選んで記入（例：MIT License）]
- 問題データ：[JAQKET](https://sites.google.com/view/project-aio/dataset)（AI王 〜クイズAI日本一決定戦〜）の dev / test / unused、[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/deed.ja)。出典はゲーム画面の下にも表示しています。README の回答画面の画像にも JAQKET の問題文が含まれています

## 作者

Konoue Kenyu（[授業・ゼミ名を入れる]）
