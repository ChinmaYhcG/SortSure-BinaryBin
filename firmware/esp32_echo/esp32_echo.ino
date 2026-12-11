// Phase 2 bench test: echo each Serial2 line back as "ECHO,<line>". Board: ESP32 Dev Module, PSRAM Disabled.
const int PIN_RX2 = 16, PIN_TX2 = 17;
String buf;

void setup() {
  Serial.begin(115200);
  Serial2.begin(115200, SERIAL_8N1, PIN_RX2, PIN_TX2);
  delay(500);
  Serial.println("ESP32 echo ready");
}

void loop() {
  while (Serial2.available()) {
    char c = Serial2.read();
    if (c == '\n') {
      Serial2.print("ECHO,"); Serial2.print(buf); Serial2.print("\n");
      Serial.print("rx: "); Serial.println(buf);
      buf = "";
    } else if (c != '\r' && buf.length() < 200) {
      buf += c;
    }
  }
}
