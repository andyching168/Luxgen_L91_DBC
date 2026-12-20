// ============================================================================
// esp32_sonar_probe: records every edge on the parking-sensor module's CLK and
// DATA lines (Luxgen 7 MPV, module connector L-38 pin 2 = CLK, pin 13 = DATA,
// pin 16 = GND) so the protocol to the THINK+ ECU can be worked out on a PC.
//
// The two wires are logged as line A and line B; which one is CLK is worked out
// from the capture (CLK toggles in a regular burst, DATA more slowly).
//
// Read only: both pins are plain inputs with no pull-up/pull-down, so the probe
// never drives the lines. Feed them through a voltage divider (the lines are
// ~5 V per the service manual; the ESP32 takes 3.3 V max).
// Pins come from platformio.ini: S3 = GPIO6/7, classic ESP32 = GPIO34/35.
//
// Output over USB serial, one line per edge:
//     <t_us>,<a><b>        e.g. 123456789,10
// plus a status line about once a second:
//     # t=<t_us> lvl=<a><b> edges=<n> lost=<n>
// ============================================================================
#include <Arduino.h>

#include "soc/gpio_reg.h"
#ifndef PIN_A
#define PIN_A 6
#define PIN_B 7
#endif

struct Edge { uint32_t t; uint8_t lv; };
static const int N = 8192;                 // ring buffer of edges
static volatile Edge buf[N];
static volatile uint32_t head = 0, tail = 0, lost = 0, edges = 0;

static inline uint32_t IRAM_ATTR pinLevel(int pin) {
  return pin < 32 ? (REG_READ(GPIO_IN_REG) >> pin) & 1 : (REG_READ(GPIO_IN1_REG) >> (pin - 32)) & 1;
}
static inline uint8_t IRAM_ATTR levels() {
  return (pinLevel(PIN_A) << 1) | pinLevel(PIN_B);
}

static void IRAM_ATTR onEdge() {
  uint32_t t = (uint32_t)esp_timer_get_time();
  uint8_t lv = levels();
  edges++;
  uint32_t h = head, nh = (h + 1) % N;
  if (nh == tail) { lost++; return; }
  buf[h].t = t; buf[h].lv = lv;
  head = nh;
}

void setup() {
  Serial.begin(921600);
  pinMode(PIN_A, INPUT);
  pinMode(PIN_B, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_A), onEdge, CHANGE);
  attachInterrupt(digitalPinToInterrupt(PIN_B), onEdge, CHANGE);
  Serial.printf("# esp32_sonar_probe: A=GPIO%d B=GPIO%d, line = t_us,<a><b>\n", PIN_A, PIN_B);
}

void loop() {
  static uint32_t lastStatus = 0;
  char line[24];
  int n = 0;
  while (tail != head && n < 256) {        // drain in chunks
    Edge e; e.t = buf[tail].t; e.lv = buf[tail].lv;
    tail = (tail + 1) % N;
    int len = snprintf(line, sizeof line, "%lu,%d%d\n", (unsigned long)e.t, (e.lv >> 1) & 1, e.lv & 1);
    Serial.write((const uint8_t*)line, len);
    n++;
  }
  uint32_t now = millis();
  if (now - lastStatus >= 1000) {
    lastStatus = now;
    uint8_t lv = levels();
    Serial.printf("# t=%lu lvl=%d%d edges=%lu lost=%lu\n", (unsigned long)esp_timer_get_time(),
                  (lv >> 1) & 1, lv & 1, (unsigned long)edges, (unsigned long)lost);
  }
  if (n == 0) delay(1);
}
