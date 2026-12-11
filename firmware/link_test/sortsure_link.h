// SortSure link protocol v1, ESP32 side helpers. Plain C++ (no Arduino calls) so it can be
// unit-tested on a PC with g++. Frame: $<BODY>*<CS>\n, CS = XOR of the body bytes, 2 uppercase hex.
#pragma once
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <stdio.h>

static const int LINK_MAX_LINE = 255;
static const char* const LINK_CLASSES[5] = {"WET", "DRY", "METAL", "EMPTY", "OTHER"};

inline uint8_t linkXor(const char* s, size_t n) { uint8_t c = 0; for (size_t i = 0; i < n; i++) c ^= (uint8_t)s[i]; return c; }

// Writes "$body*CS\n" into out (size outSize). Returns length, or 0 if it does not fit.
inline size_t linkFrame(const char* body, char* out, size_t outSize) {
  size_t n = strlen(body);
  if (n + 5 > outSize) return 0;
  int w = snprintf(out, outSize, "$%s*%02X\n", body, linkXor(body, n));
  return (w > 0 && (size_t)w < outSize) ? (size_t)w : 0;
}

// line: one received line without '\n' (a trailing '\r' is allowed). Modified in place.
// Returns a pointer to the body, or nullptr if the frame is invalid.
inline char* linkUnframe(char* line) {
  size_t n = strlen(line);
  if (n && line[n - 1] == '\r') line[--n] = 0;
  if (n < 4 || n > (size_t)LINK_MAX_LINE || line[0] != '$' || line[n - 3] != '*') return nullptr;
  char h1 = line[n - 2], h2 = line[n - 1];
  auto hv = [](char c) -> int { return (c >= '0' && c <= '9') ? c - '0' : (c >= 'A' && c <= 'F') ? c - 'A' + 10 : -1; };
  int a = hv(h1), b = hv(h2);
  if (a < 0 || b < 0) return nullptr;
  if (linkXor(line + 1, n - 4) != (uint8_t)(a * 16 + b)) return nullptr;
  line[n - 3] = 0;
  return line + 1;
}

inline int linkClassIndex(const char* c) { for (int i = 0; i < 5; i++) if (strcmp(c, LINK_CLASSES[i]) == 0) return i; return -1; }

// "RES,<seq>,<CLASS>,<conf>" -> true and outputs. Class must be whitelisted, conf "d.dd" in [0,1].
inline bool linkParseRes(const char* body, uint16_t* seq, int* cls, float* conf) {
  char buf[64];
  if (strlen(body) >= sizeof(buf) || strncmp(body, "RES,", 4) != 0) return false;
  strcpy(buf, body + 4);
  char* f1 = buf; char* c1 = strchr(f1, ','); if (!c1) return false; *c1 = 0;
  char* f2 = c1 + 1; char* c2 = strchr(f2, ','); if (!c2) return false; *c2 = 0;
  char* f3 = c2 + 1; if (strchr(f3, ',')) return false;
  char* end; long s = strtol(f1, &end, 10); if (*f1 == 0 || *end || s < 1 || s > 9999) return false;
  int k = linkClassIndex(f2); if (k < 0) return false;
  if (strlen(f3) != 4 || f3[1] != '.' ) return false;
  float v = strtof(f3, &end); if (*end || v < 0.0f || v > 1.0f) return false;
  *seq = (uint16_t)s; *cls = k; *conf = v; return true;
}

// "HB,<STATE>" -> 1 READY, 0 other known state, -1 invalid.
inline int linkParseHb(const char* body) {
  if (strncmp(body, "HB,", 3) != 0) return -1;
  const char* s = body + 3;
  if (!strcmp(s, "READY")) return 1;
  if (!strcmp(s, "NOMODEL") || !strcmp(s, "NOCAM") || !strcmp(s, "STALL")) return 0;
  return -1;
}
