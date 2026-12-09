// Hayaoshi ブラウザ側（プレイヤーどうしの早押しクイズ）
// サーバーから届く state（ゲームの状態まるごと）をもとに画面を描き直す。
// URL の末尾が #pad ならスマホ回答パッドとして動く。
"use strict";

const $ = (id) => document.getElementById(id);
const isPad = location.hash === "#pad";
let ws = null;
let state = null;
let deadlineAt = 0;          // 解答の締め切り（performance.now() 基準）
let answerTime = 15;
let lastBuzzKey = "";        // 解答欄を空にするタイミングの判定用
let padPlayer = null;
try { padPlayer = Number(localStorage.getItem("padPlayer")) || null; } catch (e) { /* 保存できない環境 */ }

// ------------------------------------------------------------ 通信
function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/client`);
  ws.onopen = () => setBadge("badge-server", true);
  ws.onclose = () => { setBadge("badge-server", false); setTimeout(connect, 1500); };
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "state") { state = msg; render(); }
    else onEvent(msg);
  };
}
function send(msg) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(msg)); }
function setBadge(id, on) { $(id).classList.toggle("on", on); $(id).classList.toggle("off", !on); }

// ------------------------------------------------------------ 効果音（Mac のスピーカーから出す）と振動
// ブラウザは、画面を一度クリックするかキーを押すまで音を出せない。
// 最初の操作（スタートボタンなど）で音の準備をしておく。
let audioCtx = null;
function unlockAudio() {
  if (isPad) return;
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === "suspended") audioCtx.resume();
  } catch (e) { /* 音を出せない環境 */ }
}
// notes: [周波数Hz, 長さ秒] の並び
function playNotes(notes, type = "sine", volume = 0.25) {
  if (isPad || !$("sound").checked || !audioCtx) return;
  let t = audioCtx.currentTime + 0.01;
  notes.forEach(([freq, dur]) => {
    if (freq === 0) { t += dur; return; }   // 0 は休み（無音）
    const o = audioCtx.createOscillator(), g = audioCtx.createGain();
    o.type = type;
    o.frequency.value = freq;
    g.gain.setValueAtTime(0, t);
    g.gain.linearRampToValueAtTime(volume, t + 0.01);
    g.gain.setValueAtTime(volume, t + dur * 0.7);
    g.gain.linearRampToValueAtTime(0, t + dur);
    o.connect(g); g.connect(audioCtx.destination);
    o.start(t); o.stop(t + dur + 0.02);
    t += dur;
  });
}
const SOUND = {
  buzz: () => playNotes([[1568, 0.09], [2093, 0.22]], "square", 0.12),          // 早押し「ピコッ」
  correct: () => playNotes([[1319, 0.25], [1047, 0.6]], "sine", 0.35),          // 正解「ピンポーン」
  wrong: () => playNotes([[140, 0.35], [0, 0.08], [140, 0.6]], "sawtooth", 0.18), // 不正解「ブッブー」
  reveal: () => playNotes([[784, 0.15], [988, 0.15], [1175, 0.35]], "triangle", 0.25), // 正解の表示
  next: () => playNotes([[1047, 0.12]], "triangle", 0.2),                       // 次の問題
};

function vibrate(pattern) { if (navigator.vibrate) navigator.vibrate(pattern); }   // Android の Chrome など

function onEvent(msg) {
  if (msg.type === "buzz") {
    SOUND.buzz();
    if (isPad && msg.player === padPlayer) vibrate(200);
  } else if (msg.type === "judge") {
    if (msg.correct) SOUND.correct(); else SOUND.wrong();
    if (isPad && msg.player === padPlayer) {
      vibrate(msg.correct ? [100, 60, 100] : 500);
      flash(msg.correct);
    }
  } else if (msg.type === "reveal") {
    if (!lastJudgeCorrect) SOUND.reveal();   // 正解したときは正解音だけ鳴らす
  } else if (msg.type === "question") {
    if (msg.idx > 0) SOUND.next();
  }
  if (msg.type === "judge") lastJudgeCorrect = msg.correct;
  if (msg.type === "question") lastJudgeCorrect = false;
}
let lastJudgeCorrect = false;
function flash(good) {
  document.body.classList.remove("flash-good", "flash-bad");
  void document.body.offsetWidth;
  document.body.classList.add(good ? "flash-good" : "flash-bad");
}

// ------------------------------------------------------------ 共通の描画
function nameOf(id) {
  const p = state.players.find((x) => x.id === id);
  return p ? p.name : "?";
}
function render() {
  if (!state) return;
  setBadge("badge-arduino", state.arduino);
  answerTime = state.answer_time;
  const key = `${state.idx}-${state.buzzer}-${state.phase === "answering"}`;
  if (state.phase === "answering" && state.remaining != null && key !== lastBuzzKey) {
    deadlineAt = performance.now() + state.remaining * 1000;
    $("answer-input").value = "";
    $("pad-input").value = "";
  }
  lastBuzzKey = key;
  $("credits").textContent = state.credits && state.credits.length ? `問題の出典：${state.credits.join("、")}` : "";
  if (isPad) renderPad(); else renderMain();
}

// ------------------------------------------------------------ メイン画面
function renderMain() {
  const ph = state.phase;
  $("lobby").hidden = ph !== "lobby";
  $("quiz").hidden = ["lobby", "finished"].includes(ph);
  $("finished").hidden = ph !== "finished";
  if (ph === "lobby") renderLobby();
  else if (ph === "finished") renderFinished();
  else renderQuiz();
}

function renderLobby() {
  const g = $("genre");
  if (g.options.length !== state.genres.length + 1) {
    g.innerHTML = '<option value="all">すべて</option>' +
      state.genres.map((x) => `<option value="${x}">${x}</option>`).join("");
  }
  $("lobby-info").textContent =
    `読み込んだ問題：${state.question_count}問　／　スマホで答えるときに開くアドレス：${state.server_url || location.origin}/#pad`;
  applyPlayersUI();
}

function applyPlayersUI() {
  const n = Number($("players").value);
  for (let i = 1; i <= 4; i++) $(`name${i}`).hidden = i > n;
}

function renderQuiz() {
  const ph = state.phase;
  const qg = state.question_genre ? `　<span class="qgenre">${escapeHtml(state.question_genre)}</span>` : "";
  $("progress").innerHTML = `第<b>${state.idx + 1}</b>問 / ${state.total}${qg}`;

  // 得点表
  $("scoreboard").innerHTML = state.players.map((p) => {
    const cls = [`score`, `p${p.id}`, state.buzzer === p.id && ph === "answering" ? "buzz" : "", p.locked ? "locked" : ""].join(" ");
    return `<div class="${cls}"><div class="nm">${escapeHtml(p.name)}</div><div class="pt">${p.score}</div></div>`;
  }).join("");

  // 問題文
  const qt = $("question-text");
  qt.textContent = state.text;
  qt.classList.toggle("reading", ph === "reading" && state.pos < state.length);

  // 状況メッセージ
  const st = $("status");
  let msg = "", strong = false;
  const lr = state.last_result;
  if (ph === "reading") {
    const lockedAll = state.players.every((p) => p.locked);
    if (lockedAll) msg = "全員が解答しました。司会者ボタンで正解を表示します";
    else if (state.pos >= state.length) { msg = "問題文はここまで。押す人がいなければ司会者ボタンで正解を表示"; strong = true; }
    else msg = state.arduino ? "わかったらボタンを押そう！" : "わかったらボタンを押そう！（シミュレーター：1〜4キー）";
  } else if (ph === "answering") {
    msg = `${nameOf(state.buzzer)} さんが押しました！`;
    strong = true;
  } else if (ph === "judged") {
    msg = "問題文の続きを表示します…";
  } else if (ph === "revealed") {
    msg = "司会者ボタンで次の問題へ"; strong = true;
    if (state.idx + 1 >= state.total) msg = "司会者ボタンで結果発表へ";
  }
  st.textContent = msg;
  st.classList.toggle("strong", strong);

  // 解答入力（人間）
  const humanAnswering = ph === "answering" && state.buzzer != null;
  const panel = $("answer-panel");
  const wasHidden = panel.hidden;
  panel.hidden = !humanAnswering;
  if (humanAnswering) {
    $("answer-name").textContent = nameOf(state.buzzer);
    if (wasHidden) setTimeout(() => $("answer-input").focus(), 0);
  }

  // 判定結果
  const showResult = lr && (ph === "judged" || ph === "revealed");
  $("result-panel").hidden = !showResult;
  if (showResult) {
    $("result-mark").textContent = lr.correct ? "○" : "×";
    $("result-mark").className = `result-mark ${lr.correct ? "good" : "bad"}`;
    const who = nameOf(lr.player);
    const said = lr.timeout ? "（時間切れ）" : `「${escapeHtml(lr.text || "")}」`;
    const pts = lr.points > 0 ? `+${lr.points}点` : "得点なし";
    $("result-text").innerHTML = `${escapeHtml(who)}：${said}　${pts}${lr.overridden ? "（判定修正）" : ""}`;
    $("ov-correct").hidden = lr.correct;
    $("ov-wrong").hidden = !lr.correct;
  }

  // 正解
  $("reveal-panel").hidden = !state.answer;
  if (state.answer) $("reveal-answer").textContent = state.answer;
}

function renderFinished() {
  // 得点が高い人が上位。同じ得点は同じ順位にする
  const sorted = [...state.players].sort((a, b) => b.score - a.score);
  $("ranking").innerHTML = sorted.map((p) => {
    const rank = sorted.filter((q) => q.score > p.score).length + 1;
    const win = rank === 1 && p.score > 0 ? "（優勝）" : "";
    return `<li><span><span class="rk">${rank}位</span>${escapeHtml(p.name)}${win}</span><span class="pt">${p.score}点</span></li>`;
  }).join("");
  $("chart-title").textContent = "各問題で押した位置（問題文の何%で押したか）";
  $("buzz-chart").innerHTML = buzzChart(state.history, state.players);
}

// 問題ごとに、誰が問題文の何%で押したか（○正解 ×不正解）
function buzzChart(history, players) {
  const W = 760, left = 70, right = 30, rowH = 34, top = 30;
  const H = top + history.length * rowH + 40;
  const x = (r) => left + r * (W - left - right);
  const color = (id) => getComputedStyle(document.documentElement).getPropertyValue(`--p${id}`).trim();
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="押した位置のグラフ">`;
  for (let i = 0; i <= 4; i++) {
    const xx = x(i / 4);
    s += `<line x1="${xx}" x2="${xx}" y1="${top - 8}" y2="${H - 34}" stroke="#BBBBBB"/>`;
    s += `<text x="${xx}" y="${H - 14}" fill="#555555" font-size="12" text-anchor="middle">${i * 25}%</text>`;
  }
  history.forEach((h, i) => {
    const y = top + i * rowH + rowH / 2;
    s += `<text x="${left - 12}" y="${y + 4}" fill="#555555" font-size="13" text-anchor="end">第${i + 1}問</text>`;
    s += `<line x1="${x(0)}" x2="${x(1)}" y1="${y}" y2="${y}" stroke="#EEEEEE" stroke-width="10" stroke-linecap="round"/>`;
    if (!h.buzzes.length) s += `<text x="${x(1) + 6}" y="${y + 4}" fill="#555555" font-size="12">—</text>`;
    h.buzzes.forEach((b) => {
      const xx = x(b.pos / h.length);
      s += `<circle cx="${xx}" cy="${y}" r="10" fill="${color(b.player)}"/>`;
      s += `<text x="${xx}" y="${y + 4}" fill="#FFFFFF" font-size="12" font-weight="700" text-anchor="middle">${b.correct ? "○" : "×"}</text>`;
    });
  });
  s += "</svg>";
  const legend = players.map((p) =>
    `<span style="margin-right:14px"><span style="color:${color(p.id)}">●</span> ${escapeHtml(p.name)}</span>`).join("");
  return s + `<div class="hint" style="text-align:left">${legend}</div>`;
}

// ------------------------------------------------------------ スマホ回答パッド
function renderPad() {
  const humans = state.players;
  const inGame = !["lobby"].includes(state.phase) && humans.length;
  const me = humans.find((p) => p.id === padPlayer);
  $("pad-select").hidden = !!me;
  $("pad-play").hidden = !me;
  if (!me) {
    $("pad-players").innerHTML = inGame
      ? humans.map((p) => `<button data-pad="${p.id}">${p.id}. ${escapeHtml(p.name)}</button>`).join("")
      : [1, 2, 3, 4].map((i) => `<button data-pad="${i}">プレイヤー${i}</button>`).join("");
    return;
  }
  $("pad-name").textContent = me.name;
  $("pad-score").textContent = `${me.score}点`;
  const ph = state.phase;
  const myTurn = ph === "answering" && state.buzzer === padPlayer;
  const form = $("pad-form");
  const wasHidden = form.hidden;
  form.hidden = !myTurn;
  if (myTurn && wasHidden) setTimeout(() => $("pad-input").focus(), 0);
  let msg = "";
  if (ph === "lobby") msg = "ゲームの開始を待っています";
  else if (ph === "finished") msg = "結果発表！";
  else if (myTurn) msg = "あなたの解答です！";
  else if (ph === "answering") msg = `${nameOf(state.buzzer)} が解答中`;
  else if (me.locked) msg = "この問題ではもう押せません";
  else if (ph === "reading") msg = `第${state.idx + 1}問　わかったら押そう！`;
  else if (ph === "revealed") msg = `正解：${state.answer || ""}`;
  $("pad-status").textContent = msg;
  const btn = $("pad-buzz");
  btn.hidden = state.arduino;           // Arduino があるときは本物のボタンを使う
  btn.disabled = !(ph === "reading" && !me.locked);
}

// ------------------------------------------------------------ 操作
function startGame() {
  const n = Number($("players").value);
  const names = [1, 2, 3, 4].slice(0, n).map((i) => $(`name${i}`).value.trim());
  send({ type: "start", players: n, names, genre: $("genre").value, num: Number($("num").value) });
}

function submitAnswer(inputId) {
  const text = $(inputId).value.trim();
  if (!text) return;
  send({ type: "answer", text });
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function setupEvents() {
  $("players").addEventListener("change", applyPlayersUI);
  $("start").addEventListener("click", startGame);
  $("again").addEventListener("click", () => send({ type: "to_lobby" }));
  $("answer-form").addEventListener("submit", (e) => { e.preventDefault(); submitAnswer("answer-input"); });
  $("pad-form").addEventListener("submit", (e) => { e.preventDefault(); submitAnswer("pad-input"); });
  $("ov-correct").addEventListener("click", () => send({ type: "override", correct: true }));
  $("ov-wrong").addEventListener("click", () => send({ type: "override", correct: false }));
  $("sim-host").addEventListener("click", () => send({ type: "host" }));
  $("sim-lobby").addEventListener("click", () => send({ type: "to_lobby" }));
  document.querySelectorAll("[data-sim]").forEach((b) =>
    b.addEventListener("click", () => send({ type: "sim_buzz", player: Number(b.dataset.sim) })));

  $("pad-players").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    padPlayer = Number(b.dataset.pad);
    try { localStorage.setItem("padPlayer", String(padPlayer)); } catch (err) { /* 保存できない環境 */ }
    render();
  });
  $("pad-change").addEventListener("click", () => { padPlayer = null; render(); });
  $("pad-buzz").addEventListener("click", () => send({ type: "sim_buzz", player: padPlayer }));

  // キーボード（入力欄の外）: 1〜4 で早押し、Space で司会者ボタン
  document.addEventListener("keydown", (e) => {
    if (isPad || e.isComposing || ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
    if (["1", "2", "3", "4"].includes(e.key)) send({ type: "sim_buzz", player: Number(e.key) });
    if (e.key === " ") { e.preventDefault(); send({ type: "host" }); }
  });
}

// 解答の残り時間バー
function tick() {
  if (state && state.phase === "answering") {
    const rest = Math.max(0, deadlineAt - performance.now()) / 1000;
    $("countdown-bar").style.width = `${(rest / answerTime) * 100}%`;
  }
  requestAnimationFrame(tick);
}

// ------------------------------------------------------------ 起動
document.addEventListener("pointerdown", unlockAudio);
document.addEventListener("keydown", unlockAudio);
$("main-view").hidden = isPad;
$("pad-view").hidden = !isPad;
$("sim").hidden = isPad;
setupEvents();
connect();
tick();
