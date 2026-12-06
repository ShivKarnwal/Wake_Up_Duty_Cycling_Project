
/*
  Wake-Up Duty Cycling for Field Sensors
  Arduino Uno R3 — Improved Analog Sound Detection

  SOUND SENSOR:
  AO   -> A0
  DO   -> DISCONNECTED
  VCC  -> 5V
  GND  -> GND

  PUSH BUTTON:
  One side -> D3
  Other side -> GND

  GREEN LED:
  D8 -> 330 ohm resistor -> LED -> GND

  RED LED:
  D9 -> 330 ohm resistor -> LED -> GND

  ACTIVE BUZZER:
  Red wire -> D10 (use driver if required by buzzer current)
  Black wire -> GND

  Software duty-cycle simulation, not MCU deep sleep.
*/

#include <Arduino.h>
#include <stdlib.h>

// ---------------- PIN CONFIGURATION ----------------

const byte SOUND_PIN = A0;
const byte BUTTON_PIN = 3;
const byte GREEN_LED_PIN = 8;
const byte RED_LED_PIN = 9;
const byte BUZZER_PIN = 10;

// ---------------- SOUND CONFIGURATION ----------------

// Initial threshold in ADC counts (peak-to-peak).
// Tune after observing actual sound_peak readings.
const int SOUND_THRESHOLD = 45;

// Each sound measurement window is 50 ms.
const unsigned long SOUND_WINDOW_MS = 50UL;

// Minimum time between accepted sound events.
const unsigned long SOUND_COOLDOWN_MS = 800UL;

// Adaptive background tracking.
const int NOISE_MARGIN = 20;
const int MAX_NOISE_TRACKING_AMPLITUDE = 35;

// ---------------- SYSTEM CONFIGURATION ----------------

const unsigned long ACTIVE_WINDOW_MS = 8000UL;
const unsigned long STATUS_INTERVAL_MS = 300UL;
const unsigned long DEBOUNCE_MS = 35UL;

// ---------------- NODE STATE ----------------

enum NodeState {
  SLEEP_STATE,
  AWAKE_STATE
};

NodeState nodeState = SLEEP_STATE;

// ---------------- TIMERS ----------------

unsigned long awakeUntil = 0;
unsigned long lastStatusAt = 0;
unsigned long lastButtonChangeAt = 0;
unsigned long soundWindowStartedAt = 0;
unsigned long lastSoundTriggerAt = 0;

// ---------------- BUTTON VARIABLES ----------------

bool lastButtonReading = HIGH;
bool stableButtonState = HIGH;

// ---------------- SOUND VARIABLES ----------------

int soundRaw = 0;

int windowMin = 1023;
int windowMax = 0;

int soundPeak = 0;
int reportedSoundPeak = 0;

int soundBaseline = 0;
int noiseFloor = 0;

bool soundActive = false;

// ---------------- EVENT OUTPUT ----------------

void emitEvent(const char* eventName, const char* source) {

  Serial.print("{\"type\":\"event\",\"fw\":\"UNO-ANALOG-2\",\"event\":\"");
  Serial.print(eventName);

  Serial.print("\",\"source\":\"");
  Serial.print(source);

  Serial.print("\",\"state\":\"");
  Serial.print(nodeState == AWAKE_STATE ? "AWAKE" : "SLEEP");

  Serial.print("\",\"uptime_ms\":");
  Serial.print(millis());

  Serial.println("}");
}

// ---------------- STATE CONTROL ----------------

void setState(NodeState nextState, const char* source) {

  if (nodeState == nextState) return;

  nodeState = nextState;

  if (nodeState == AWAKE_STATE) {

    awakeUntil = millis() + ACTIVE_WINDOW_MS;

    digitalWrite(GREEN_LED_PIN, HIGH);
    digitalWrite(RED_LED_PIN, LOW);

    tone(BUZZER_PIN, 2200, 150);

    emitEvent("WAKE", source);

  } else {

    digitalWrite(GREEN_LED_PIN, LOW);
    digitalWrite(RED_LED_PIN, HIGH);

    noTone(BUZZER_PIN);

    emitEvent("RETURN_TO_SLEEP", "timer");
  }
}

// ---------------- ANALOG SOUND DETECTION ----------------

bool detectSound() {

  unsigned long now = millis();

  // Read instantaneous microphone voltage.
  soundRaw = analogRead(SOUND_PIN);

  // Track minimum and maximum within the current window.
  if (soundRaw < windowMin) {
    windowMin = soundRaw;
  }

  if (soundRaw > windowMax) {
    windowMax = soundRaw;
  }

  // Process after one complete measurement window.
  if (now - soundWindowStartedAt < SOUND_WINDOW_MS) {
    return false;
  }

  // Peak-to-peak amplitude.
  int amplitude = windowMax - windowMin;

  soundPeak = amplitude;

  // Preserve the largest amplitude until dashboard reporting.
  if (amplitude > reportedSoundPeak) {
    reportedSoundPeak = amplitude;
  }

  // Midpoint of microphone signal.
  soundBaseline = (windowMax + windowMin) / 2;

  // Adapt background noise estimate only during relatively quiet windows.
  if (amplitude <= MAX_NOISE_TRACKING_AMPLITUDE) {

    noiseFloor += (amplitude - noiseFloor) / 16;

  }

  // Reset measurement window.
  windowMin = 1023;
  windowMax = 0;

  soundWindowStartedAt = now;

  // Calculate effective threshold.
  int effectiveThreshold = SOUND_THRESHOLD;

  if (noiseFloor + NOISE_MARGIN > effectiveThreshold) {
    effectiveThreshold = noiseFloor + NOISE_MARGIN;
  }

  // Detect a sound event.
  bool detected = (amplitude >= effectiveThreshold);

  // Enforce cooldown to prevent repeated triggering.
  if (detected &&
      now - lastSoundTriggerAt >= SOUND_COOLDOWN_MS) {

    lastSoundTriggerAt = now;

    return true;
  }

  return false;
}

// ---------------- DASHBOARD STATUS ----------------

void emitStatus(bool soundDetected, bool buttonPressed) {

  Serial.print("{\"type\":\"status\",\"fw\":\"UNO-ANALOG-2\",\"board\":\"UNO\",\"state\":\"");

  Serial.print(nodeState == AWAKE_STATE ? "AWAKE" : "SLEEP");

  Serial.print("\",\"sound\":");
  Serial.print(soundDetected ? 1 : 0);

  Serial.print(",\"button\":");
  Serial.print(buttonPressed ? 1 : 0);

  Serial.print(",\"sound_raw\":");
  Serial.print(soundRaw);

  Serial.print(",\"sound_peak\":");
  Serial.print(reportedSoundPeak);

  Serial.print(",\"sound_baseline\":");
  Serial.print(soundBaseline);

  Serial.print(",\"noise_floor\":");
  Serial.print(noiseFloor);

  Serial.print(",\"sound_threshold\":");
  Serial.print(SOUND_THRESHOLD);

  Serial.print(",\"button_raw\":");
  Serial.print(digitalRead(BUTTON_PIN));

  Serial.print(",\"uptime_ms\":");
  Serial.print(millis());

  Serial.print(",\"active_remaining_ms\":");

  Serial.print(
    nodeState == AWAKE_STATE &&
    (long)(awakeUntil - millis()) > 0
      ? (unsigned long)(awakeUntil - millis())
      : 0
  );

  Serial.println("}");

  // Reset reported peak only after publishing it.
  reportedSoundPeak = 0;
}

// ---------------- SETUP ----------------

void setup() {

  pinMode(SOUND_PIN, INPUT);
  pinMode(BUTTON_PIN, INPUT_PULLUP);

  pinMode(GREEN_LED_PIN, OUTPUT);
  pinMode(RED_LED_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);

  digitalWrite(GREEN_LED_PIN, LOW);
  digitalWrite(RED_LED_PIN, HIGH);
  digitalWrite(BUZZER_PIN, LOW);

  Serial.begin(9600);

  delay(500);

  // Calibrate initial microphone DC level.
  long total = 0;

  for (int i = 0; i < 100; i++) {

    total += analogRead(SOUND_PIN);

    delay(5);
  }

  soundBaseline = total / 100;

  soundRaw = soundBaseline;

  noiseFloor = 0;

  soundWindowStartedAt = millis();

  lastButtonReading = digitalRead(BUTTON_PIN);
  stableButtonState = lastButtonReading;

  Serial.println(
    "{\"type\":\"event\",\"fw\":\"UNO-ANALOG-2\",\"event\":\"BOOT\",\"source\":\"arduino_uno\",\"state\":\"SLEEP\",\"uptime_ms\":0}"
  );
}

// ---------------- MAIN LOOP ----------------

void loop() {

  unsigned long now = millis();

  // 1. Process microphone.
  soundActive = detectSound();

  // 2. Read pushbutton.
  bool buttonReading = digitalRead(BUTTON_PIN);

  if (buttonReading != lastButtonReading) {

    lastButtonChangeAt = now;

    lastButtonReading = buttonReading;
  }

  // 3. Button debounce.
  bool buttonJustPressed = false;

  if ((now - lastButtonChangeAt) >= DEBOUNCE_MS &&
      stableButtonState != buttonReading) {

    stableButtonState = buttonReading;

    buttonJustPressed = (stableButtonState == LOW);
  }

  bool buttonPressed = (stableButtonState == LOW);

  // 4. Wake-up logic.
  if (nodeState == SLEEP_STATE) {

    if (soundActive) {

      setState(AWAKE_STATE, "sound");

    } else if (buttonJustPressed) {

      setState(AWAKE_STATE, "button");
    }

  }

  // 5. Return to sleep after active window.
  else if ((long)(now - awakeUntil) >= 0) {

    setState(SLEEP_STATE, "timer");
  }

  // 6. Send dashboard updates.
  if (now - lastStatusAt >= STATUS_INTERVAL_MS) {

    lastStatusAt = now;

    emitStatus(soundActive, buttonPressed);
  }

  delay(2);
}
