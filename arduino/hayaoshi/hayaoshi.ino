/*
  Hayaoshi  早押しクイズ用 Arduino UNO R4 WiFi スケッチ（プレイヤーどうしの対戦）

  役割
    - 早押しボタン（最大4個）と司会者ボタンを読む
    - 受付中に「最初に押した1人」を決めて、Mac のサーバーへ送る
    - 押した人の LED と LED マトリクスで知らせる（効果音は Mac のスピーカーから出す）

  配線
    早押しボタン P1〜P4 : D2〜D5（もう片方は GND。内部プルアップを使う）
    LED P1〜P4         : D6〜D9（470Ωの抵抗を通して GND へ）
    司会者ボタン        : D11（もう片方は GND）

  必要なライブラリ（ライブラリマネージャで入れる）
    - ArduinoHttpClient（WebSocket に使う）
    - ArduinoJson（v7）
    WiFiS3 と Arduino_LED_Matrix はボードパッケージ（Arduino UNO R4 Boards）に入っている

  通信（WebSocket / JSON、サーバーの /ws/arduino）
    受信: {"type":"arm","players":[1,2]}  受付開始（押せる人）
          {"type":"judge","correct":true}  正誤（LED マトリクスに ○× を表示）
          {"type":"reset"}                 LED を消して受付停止
    送信: {"type":"buzz","player":2}       最初に押した人
          {"type":"host"}                  司会者ボタン
*/

#include <WiFiS3.h>
#include <ArduinoHttpClient.h>
#include <ArduinoJson.h>
#include "Arduino_LED_Matrix.h"
#include "arduino_secrets.h"   // arduino_secrets.h.example をコピーして作る

// ------------------------------------------------------------ ピン
const int NUM_PLAYERS = 4;
const int BTN_PINS[NUM_PLAYERS] = {2, 3, 4, 5};
const int LED_PINS[NUM_PLAYERS] = {6, 7, 8, 9};
const int HOST_PIN = 11;
const unsigned long HOST_DEBOUNCE_MS = 20;   // 司会者ボタンのチャタリング対策

// ------------------------------------------------------------ 通信
WiFiClient wifi;
WebSocketClient ws(wifi, SERVER_HOST, SERVER_PORT);
unsigned long lastConnectTry = 0;

// ------------------------------------------------------------ 状態
ArduinoLEDMatrix matrix;
bool armed = false;
bool allowed[NUM_PLAYERS + 1];   // [1..4] = プレイヤー（[0] は使わない）
int winner = -1;
int lastBtn[NUM_PLAYERS];
int hostStable = HIGH, hostLastRead = HIGH;
unsigned long hostChangedAt = 0;

// ------------------------------------------------------------ LED マトリクス（8行×12列）
uint8_t frame[8][12];

// 5×7 の文字（各行の下位5ビットを使う）
const uint8_t GLYPH_1[7] = {0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110};
const uint8_t GLYPH_2[7] = {0b01110, 0b10001, 0b00001, 0b00010, 0b00100, 0b01000, 0b11111};
const uint8_t GLYPH_3[7] = {0b11110, 0b00001, 0b00001, 0b01110, 0b00001, 0b00001, 0b11110};
const uint8_t GLYPH_4[7] = {0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010};
const uint8_t GLYPH_Q[7] = {0b01110, 0b10001, 0b00001, 0b00010, 0b00100, 0b00000, 0b00100};
const uint8_t* DIGITS[NUM_PLAYERS] = {GLYPH_1, GLYPH_2, GLYPH_3, GLYPH_4};

// 8×8 の記号（各行の8ビット）
const uint8_t ICON_CIRCLE[8] = {0b00111100, 0b01000010, 0b10000001, 0b10000001,
                                0b10000001, 0b10000001, 0b01000010, 0b00111100};
const uint8_t ICON_CROSS[8]  = {0b10000001, 0b01000010, 0b00100100, 0b00011000,
                                0b00011000, 0b00100100, 0b01000010, 0b10000001};

void clearFrame() { memset(frame, 0, sizeof(frame)); }

void drawGlyph5x7(const uint8_t* g, int col) {
  for (int r = 0; r < 7; r++)
    for (int c = 0; c < 5; c++)
      if (g[r] & (1 << (4 - c))) frame[r][col + c] = 1;
}

void drawIcon8x8(const uint8_t* icon, int col) {
  for (int r = 0; r < 8; r++)
    for (int c = 0; c < 8; c++)
      if (icon[r] & (1 << (7 - c))) frame[r][col + c] = 1;
}

void showPlayer(int p) {          // p: 1〜4 = プレイヤー
  clearFrame();
  drawGlyph5x7(DIGITS[p - 1], 4);
  matrix.renderBitmap(frame, 8, 12);
}
void showIcon(const uint8_t* icon) { clearFrame(); drawIcon8x8(icon, 2); matrix.renderBitmap(frame, 8, 12); }
void showReady() { clearFrame(); drawGlyph5x7(GLYPH_Q, 4); matrix.renderBitmap(frame, 8, 12); }
void showBlank() { clearFrame(); matrix.renderBitmap(frame, 8, 12); }

// ------------------------------------------------------------ LED
void ledsOff() { for (int i = 0; i < NUM_PLAYERS; i++) digitalWrite(LED_PINS[i], LOW); }
void ledOn(int p) { if (p >= 1 && p <= NUM_PLAYERS) digitalWrite(LED_PINS[p - 1], HIGH); }

// ------------------------------------------------------------ 送信
void sendJson(JsonDocument& doc) {
  if (!ws.connected()) return;
  String out;
  serializeJson(doc, out);
  ws.beginMessage(TYPE_TEXT);
  ws.print(out);
  ws.endMessage();
}
void sendBuzz(int player) {
  JsonDocument doc;
  doc["type"] = "buzz";
  doc["player"] = player;
  sendJson(doc);
}
void sendHost() {
  JsonDocument doc;
  doc["type"] = "host";
  sendJson(doc);
}

// ------------------------------------------------------------ 早押しの判定
void decideWinner(int p) {
  armed = false;            // 最初の1人で受付を締め切る（2人目以降は無視）
  winner = p;
  ledsOff();
  ledOn(p);
  showPlayer(p);
  sendBuzz(p);
  Serial.print("buzz: "); Serial.println(p);
}

void pollButtons() {
  for (int i = 0; i < NUM_PLAYERS; i++) {
    int v = digitalRead(BTN_PINS[i]);
    bool pressed = (lastBtn[i] == HIGH && v == LOW);   // 押した瞬間だけ（押しっぱなしは無効）
    lastBtn[i] = v;
    if (pressed && armed && allowed[i + 1]) decideWinner(i + 1);
  }
  // 司会者ボタン（20ms 同じ値が続いたら確定）
  int h = digitalRead(HOST_PIN);
  if (h != hostLastRead) { hostLastRead = h; hostChangedAt = millis(); }
  if (millis() - hostChangedAt >= HOST_DEBOUNCE_MS && h != hostStable) {
    hostStable = h;
    if (hostStable == LOW) { sendHost(); Serial.println("host"); }
  }
}

// ------------------------------------------------------------ 受信
void handleMessage(const String& text) {
  JsonDocument doc;
  if (deserializeJson(doc, text)) return;
  const char* type = doc["type"] | "";

  if (strcmp(type, "arm") == 0) {
    for (int i = 0; i <= NUM_PLAYERS; i++) allowed[i] = false;
    for (JsonVariant v : doc["players"].as<JsonArray>()) {
      int p = v.as<int>();
      if (p >= 1 && p <= NUM_PLAYERS) allowed[p] = true;
    }
    winner = -1;
    armed = true;
    ledsOff();
    showReady();
    // いま押しっぱなしのボタンは、離してから押し直すまで無効にする
    for (int i = 0; i < NUM_PLAYERS; i++) lastBtn[i] = digitalRead(BTN_PINS[i]);
  } else if (strcmp(type, "judge") == 0) {
    bool ok = doc["correct"] | false;
    showIcon(ok ? ICON_CIRCLE : ICON_CROSS);
  } else if (strcmp(type, "reset") == 0) {
    armed = false;
    winner = -1;
    ledsOff();
    showBlank();
  }
}

// ------------------------------------------------------------ 接続
void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.print("Wi-Fi に接続中: "); Serial.println(SECRET_SSID);
  while (WiFi.begin(SECRET_SSID, SECRET_PASS) != WL_CONNECTED) {
    Serial.println("  再試行します");
    delay(2000);
  }
  Serial.print("Wi-Fi 接続 OK  IP: "); Serial.println(WiFi.localIP());
}

void connectServer() {
  if (ws.connected() || millis() - lastConnectTry < 3000) return;
  lastConnectTry = millis();
  connectWiFi();
  Serial.print("サーバーに接続中: "); Serial.print(SERVER_HOST); Serial.print(":"); Serial.println(SERVER_PORT);
  if (ws.begin("/ws/arduino") == 0) {
    Serial.println("サーバー接続 OK");
    JsonDocument doc;
    doc["type"] = "hello";
    doc["board"] = "UNO R4 WiFi";
    sendJson(doc);
  } else {
    Serial.println("サーバーに接続できません（IP アドレスとサーバーの起動を確認）");
  }
}

// ------------------------------------------------------------ setup / loop
void setup() {
  Serial.begin(115200);
  for (int i = 0; i < NUM_PLAYERS; i++) {
    pinMode(BTN_PINS[i], INPUT_PULLUP);
    pinMode(LED_PINS[i], OUTPUT);
    lastBtn[i] = HIGH;
  }
  pinMode(HOST_PIN, INPUT_PULLUP);
  matrix.begin();
  showBlank();
  // 起動確認: LED を順に光らせる
  for (int i = 0; i < NUM_PLAYERS; i++) { digitalWrite(LED_PINS[i], HIGH); delay(120); digitalWrite(LED_PINS[i], LOW); }
  connectWiFi();
}

void loop() {
  if (!ws.connected()) {
    armed = false;
    connectServer();
  }
  pollButtons();
  int size = ws.parseMessage();
  if (size > 0) {
    String msg = ws.readString();
    Serial.print("recv: "); Serial.println(msg);
    handleMessage(msg);
  }
}
