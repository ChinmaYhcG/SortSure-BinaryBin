// SortSure link_test: ESP32 side of link protocol v1, WITHOUT sensors or motors.
// Purpose: test the Pi <-> ESP32 protocol on the bench before it goes into SortSure_esp32.ino.
// Fake sensor values are used; type commands in the Arduino Serial Monitor (115200, Newline):
//   go    simulate an item, metal = 0        gom   simulate an item, metal = 1
//   bad   send a request with a wrong checksum (Pi must ignore it -> timeout -> residual)
//   stat  print counters
// Wiring (same as the echo test): ESP32 G16 (RX2) <- 470R <- Pi pin 8; ESP32 G17 (TX2) -> 470R -> Pi pin 10; GND-GND.
// Board: ESP32 Dev Module, PSRAM Disabled.
//
// ROUTING POLICY BELOW IS PROVISIONAL (team has not agreed the decision rules). It only prints
// the route; nothing moves.
#include "sortsure_link.h"

#define PIN_PI_RX 16
#define PIN_PI_TX 17

const unsigned long DECISION_TIMEOUT_MS = 2000;  // provisional (Phase 5.2); set after the full-system test
const unsigned long HB_LOST_MS = 3000;
const int READY_STREAK_NEEDED = 3;               // consecutive READY heartbeats before trusting the Pi again
const float CONF_LOW = 0.50f, CONF_HIGH = 0.85f; // same thresholds as SortSure_esp32.ino

enum State { IDLE, WAIT_RES };
State state = IDLE;
uint16_t seqCounter = 0, outstanding = 0;
unsigned long sentAt = 0, lastHbMs = 0;
int readyStreak = 0, lastHbState = -2;
bool retried = false, gMetal = false;
int gMass = 120, gHeight = 85;
unsigned long cntBad = 0, cntStale = 0, cntTimeout = 0, cntRes = 0, cntHb = 0;
char rx[LINK_MAX_LINE + 1]; size_t rxLen = 0; bool rxOverflow = false;

bool piAlive() { return lastHbMs != 0 && millis() - lastHbMs < HB_LOST_MS; }
bool piReady() { return piAlive() && readyStreak >= READY_STREAK_NEEDED; }

void sendBody(const char* body) {
  char out[LINK_MAX_LINE + 8];
  size_t n = linkFrame(body, out, sizeof out);
  if (n) Serial2.write((const uint8_t*)out, n);
}

void finish(const char* route, const char* why) {
  Serial.printf("RESULT,%s,%s\n", route, why);
  state = IDLE; outstanding = 0; retried = false;
}

void sendReq() {
  seqCounter = seqCounter >= 9999 ? 1 : seqCounter + 1;
  outstanding = seqCounter;
  char body[80];
  snprintf(body, sizeof body, "REQ,%u,mass_g=%d,metal=%d,height_mm=%d", outstanding, gMass, gMetal ? 1 : 0, gHeight);
  sendBody(body);
  sentAt = millis(); state = WAIT_RES;
  Serial.printf("EVENT,req_sent,seq=%u\n", outstanding);
}

void startItem(bool metal) {
  if (state != IDLE) { Serial.println("EVENT,busy_ignored"); return; }
  gMetal = metal; retried = false;
  if (!piReady()) { finish("RESIDUAL", piAlive() ? "pi_not_ready" : "pi_offline"); return; }
  sendReq();
}

// PROVISIONAL policy: whitelist done by linkParseRes; everything uncertain -> residual.
void decide(int cls, float conf) {
  const char* c = LINK_CLASSES[cls];
  if (!strcmp(c, "OTHER")) return finish("RESIDUAL", "class_other");
  if (!strcmp(c, "EMPTY")) return finish("RESIDUAL", "camera_says_empty");
  if (conf < CONF_LOW) return finish("RESIDUAL", "low_conf");
  bool isMetal = !strcmp(c, "METAL");
  if (isMetal != gMetal) return finish("RESIDUAL", "metal_conflict");
  if (conf < CONF_HIGH) {
    if (!retried) { retried = true; Serial.println("EVENT,retry_mid_conf"); sendReq(); return; }
    return finish("RESIDUAL", "mid_conf_after_retry");
  }
  finish(c, "ok");
}

void handleBody(const char* body) {
  int hb = linkParseHb(body);
  if (hb >= 0) {
    cntHb++; lastHbMs = millis();
    readyStreak = hb == 1 ? min(readyStreak + 1, 1000) : 0;
    if (hb != lastHbState) { Serial.printf("EVENT,pi_hb,%s\n", body + 3); lastHbState = hb; }
    return;
  }
  uint16_t s; int k; float conf;
  if (!strncmp(body, "RES,", 4)) {
    if (!linkParseRes(body, &s, &k, &conf)) { cntBad++; Serial.printf("EVENT,res_rejected,%s\n", body); return; }  // not whitelisted
    if (state != WAIT_RES || s != outstanding) { cntStale++; Serial.printf("EVENT,stale_res,seq=%u\n", s); return; }
    cntRes++;
    Serial.printf("EVENT,res,seq=%u,%s,%.2f,%lums\n", s, LINK_CLASSES[k], conf, millis() - sentAt);
    decide(k, conf);
    return;
  }
  cntBad++;
}

// Call often, including inside any wait. Never blocks.
void pollLink() {
  while (Serial2.available()) {
    char ch = (char)Serial2.read();
    if (ch == '\n') {
      rx[rxLen] = 0;
      if (rxOverflow) cntBad++;
      else if (rxLen) { char* body = linkUnframe(rx); if (body) handleBody(body); else cntBad++; }
      rxLen = 0; rxOverflow = false;
    } else if (rxLen < LINK_MAX_LINE) rx[rxLen++] = ch;
    else rxOverflow = true;
  }
  if (lastHbMs && !piAlive() && readyStreak) { readyStreak = 0; Serial.println("EVENT,pi_hb_lost"); lastHbState = -2; }
  if (state == WAIT_RES && millis() - sentAt > DECISION_TIMEOUT_MS) { cntTimeout++; finish("RESIDUAL", "pi_timeout"); }
}

void handleUsb() {
  static char cmd[16]; static size_t n = 0;
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\r') continue;
    if (ch != '\n') { if (n < sizeof cmd - 1) cmd[n++] = ch; continue; }
    cmd[n] = 0; n = 0;
    if (!strcmp(cmd, "go")) startItem(false);
    else if (!strcmp(cmd, "gom")) startItem(true);
    else if (!strcmp(cmd, "bad")) {
      if (state != IDLE) { Serial.println("EVENT,busy_ignored"); continue; }
      seqCounter = seqCounter >= 9999 ? 1 : seqCounter + 1; outstanding = seqCounter;
      Serial2.printf("$REQ,%u,mass_g=1,metal=0,height_mm=1*00\n", outstanding);   // deliberately wrong checksum
      sentAt = millis(); state = WAIT_RES; gMetal = false; retried = true;
      Serial.printf("EVENT,bad_req_sent,seq=%u\n", outstanding);
    }
    else if (!strcmp(cmd, "stat"))
      Serial.printf("STAT,pi_ready=%d,alive=%d,streak=%d,hb=%lu,res=%lu,stale=%lu,bad=%lu,timeouts=%lu\n",
                    piReady(), piAlive(), readyStreak, cntHb, cntRes, cntStale, cntBad, cntTimeout);
    else if (n == 0 && cmd[0]) Serial.println("commands: go | gom | bad | stat");
  }
}

void setup() {
  Serial.begin(115200);
  Serial2.setRxBufferSize(1024);                       // must be called before begin()
  Serial2.begin(115200, SERIAL_8N1, PIN_PI_RX, PIN_PI_TX);
  delay(200);
  Serial.println("link_test v1 ready. commands: go | gom | bad | stat");
}

void loop() {
  pollLink();
  handleUsb();
}
