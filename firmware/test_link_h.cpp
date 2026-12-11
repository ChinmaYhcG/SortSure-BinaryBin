#include "link_test/sortsure_link.h"
#include <cstdio>
int fails = 0, n = 0;
void ok(const char* name, bool c) { n++; if (!c) fails++; printf("%s %s\n", c ? "PASS" : "FAIL", name); }
int main(int argc, char** argv) {
  char out[300], line[300];
  linkFrame("REQ,42,mass_g=120,metal=0,height_mm=85", out, sizeof out);
  printf("FRAME %s", out);                                  // compared with Python below
  strcpy(line, argv[1]); char* b = linkUnframe(line); ok("unframe Python HB", b && !strcmp(b, "HB,READY"));
  strcpy(line, argv[2]); b = linkUnframe(line); uint16_t s; int k; float c;
  ok("unframe Python RES", b && linkParseRes(b, &s, &k, &c) && s == 7 && k == 2 && c > 0.909f && c < 0.911f);
  strcpy(line, "$HB,READY*00"); ok("bad checksum rejected", !linkUnframe(line));
  strcpy(line, argv[1]); strcat(line, "\r"); ok("CR tolerated", linkUnframe(line) != nullptr);
  ok("unknown class rejected", !linkParseRes("RES,7,PET,0.91", &s, &k, &c));
  ok("conf > 1 rejected", !linkParseRes("RES,7,WET,1.50", &s, &k, &c));
  ok("conf format rejected", !linkParseRes("RES,7,WET,0.9", &s, &k, &c));
  ok("seq 0 rejected", !linkParseRes("RES,0,WET,0.90", &s, &k, &c));
  ok("extra field rejected", !linkParseRes("RES,7,WET,0.90,1", &s, &k, &c));
  ok("HB states", linkParseHb("HB,READY") == 1 && linkParseHb("HB,STALL") == 0 && linkParseHb("HB,FOO") == -1);
  ok("frame too small buffer -> 0", linkFrame("REQ,1", out, 6) == 0);
  printf("%d/%d passed\n", n - fails, n);
  return fails;
}
