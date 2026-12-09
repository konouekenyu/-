#!/usr/bin/env bash
# GitHub に最初の Issue をまとめて作る（gh CLI が必要: brew install gh → gh auth login）
# 使い方: リポジトリのフォルダで  bash scripts/create_issues.sh
# 作った Issue は GitHub の Projects（カンバン）に追加して進み具合を管理する。
set -euo pipefail

create() { gh issue create --title "$1" --body "$2" --label "$3" || true; }

for l in hardware server web docs; do gh label create "$l" --force >/dev/null 2>&1 || true; done

create "Arduino: ボタン4個・LED・ブザー・司会者ボタンを配線する" "仕様書のピン配置どおりに配線し、起動時に LED が順に光ることを確認する" hardware
create "Arduino: Wi-Fi と WebSocket でサーバーに接続する" "arduino_secrets.h を作り、サーバーのログに「Arduino が接続しました」と出ることを確認する" hardware
create "Arduino: 早押しの判定と LED マトリクス表示を確認する" "受付中に最初の1人だけが記録され、番号・○×が表示されること" hardware
create "サーバー: 対戦モードの通し動作を確認する" "python -m tests.sim_test が通ること、実機で1ゲーム遊べること" server
create "Web: 出題・回答・結果画面の見た目を整える" "スマホ回答パッド（#pad）も確認する" web
create "問題: JAQKET をダウンロードして変換する" "dev / test を scripts/convert_jaqket.py で data/jaqket.json にする。出典表示も確認する" server
create "発表: 最終ゼミのデモ準備" "予備のテザリング、通しリハーサル、生成AIとの対話履歴を docs/ai-log にまとめる" docs
