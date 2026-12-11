// SortSure dataset light: WS2812-type ring, constant white.  UNTESTED ON HARDWARE.
// Library: "Adafruit NeoPixel" (Arduino Library Manager). Board: ESP32 Dev Module, PSRAM Disabled.
//
// Wiring (power off while wiring):
//   ring DI  <- 330 ohm <- ESP32 G15  (G15 = ESP_LIGHT net in the pin map; use DI, NOT DO)
//   ring 5V  <- ESP32 V5 pin (USB 5 V)  -- only at the low brightness below
//   ring GND <- ESP32 GND
//
// Record the three values below in the dataset notes. The final firmware MUST use the same
// LED count, colour and brightness, or the demo light will not match the dataset light.

#include <Adafruit_NeoPixel.h>

const int     PIN_RING   = 15;   // ESP_LIGHT net
const int     NUM_LEDS   = 12;   // UNCONFIRMED: count the LEDs on your ring and change this
const uint8_t BRIGHTNESS = 64;   // of 255. Do not raise while powered from laptop USB.

Adafruit_NeoPixel ring(NUM_LEDS, PIN_RING, NEO_GRB + NEO_KHZ800);

void setup() {
  Serial.begin(115200);
  ring.begin();
  ring.setBrightness(BRIGHTNESS);
  for (int i = 0; i < NUM_LEDS; i++) ring.setPixelColor(i, ring.Color(255, 255, 255));  // white: colour order irrelevant
  ring.show();
  Serial.printf("ring on: %d LEDs, brightness %d/255, white\n", NUM_LEDS, BRIGHTNESS);
}

void loop() {
  delay(1000);
}
