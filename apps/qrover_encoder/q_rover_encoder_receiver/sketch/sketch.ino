#include <Arduino.h>
#include <Arduino_RouterBridge.h>
#include <Wire.h>
#include <VL53L0X.h>
#include <math.h>

// ToF용 ZIP은 패키징할 때 활성화한다.
#ifndef ROVER_TOF_ENABLED
#define ROVER_TOF_ENABLED 0
#endif

static_assert(
  ROVER_TOF_ENABLED == 0 || ROVER_TOF_ENABLED == 1,
  "ROVER_TOF_ENABLED must be 0 or 1."
);

#ifndef WHEEL_TUNING_VERIFIED
#define WHEEL_TUNING_VERIFIED 1
#endif

static_assert(
  WHEEL_TUNING_VERIFIED == 1,
  "Measure wheel PWM/polarity and set WHEEL_TUNING_VERIFIED=1."
);

// 모터와 엔코더 핀
constexpr int LI1 = 5;
constexpr int LI2 = 3;
constexpr int RI1 = 6;
constexpr int RI2 = 9;
constexpr int LE = 2;
constexpr int RE = 7;

// D8은 트랜지스터를 거쳐 능동 부저를 켜고 끈다.
constexpr int BUZZER_PIN = 8;
bool arrivalBeepActive = false;
unsigned long arrivalBeepStartedAt = 0;

constexpr int LEFT_FORWARD_SIGN = 1;
constexpr int RIGHT_FORWARD_SIGN = -1;

static_assert(
  (LEFT_FORWARD_SIGN == 1 || LEFT_FORWARD_SIGN == -1) &&
  (RIGHT_FORWARD_SIGN == 1 || RIGHT_FORWARD_SIGN == -1),
  "Check wheel polarity."
);

// 사용자 시험 PWM
constexpr int FORWARD_PWM = 150;
constexpr int TURN_PWM = 150;
constexpr int FINE_TURN_PWM = 150;
constexpr int MIN_PWM = 32;
constexpr int MAX_PWM = 150;
constexpr float KP = 5.0f;

constexpr unsigned long HEARTBEAT_MS = 2000;
constexpr unsigned long STALL_MS = 1500;
constexpr unsigned long JOB_MS = 6000;
constexpr unsigned long TOF_MAX_AGE_MS = 150;
constexpr unsigned long CONTROL_MS = 10;
constexpr int TOF_STOP_MM = 120;
constexpr int TOF_RESUME_MM = 150;
constexpr int TOF_CLEAR_SAMPLES = 3;
// TCP 응답의 일시 정지 상태. 음수 MCU 고장과 달리 연결을 유지한다.
constexpr int TOF_WAIT = 2;
constexpr int TOF_SAMPLE_WAIT = 3;

static_assert(
  MIN_PWM <= FINE_TURN_PWM &&
  FINE_TURN_PWM <= TURN_PWM &&
  TURN_PWM <= MAX_PWM,
  "Check measured pivot PWM and motor limits."
);

// 엔코더 누적 펄스
volatile unsigned long lc = 0;
volatile unsigned long rc = 0;

// 2ms 미만 간격의 반복 에지를 제외한다.
// 실제 센서 분해능과 최대 회전 속도로 확인할 초기값이다.
constexpr unsigned long ENCODER_MIN_EDGE_US = 2000;
volatile unsigned long lastLeftEdgeUs = 0;
volatile unsigned long lastRightEdgeUs = 0;

void onL() {
  unsigned long now = micros();
  if (now - lastLeftEdgeUs < ENCODER_MIN_EDGE_US) return;
  ++lc;
  lastLeftEdgeUs = now;
}

void onR() {
  unsigned long now = micros();
  if (now - lastRightEdgeUs < ENCODER_MIN_EDGE_US) return;
  ++rc;
  lastRightEdgeUs = now;
}

void snapshot(unsigned long &l, unsigned long &r) {
  noInterrupts();
  l = lc;
  r = rc;
  interrupts();
}

VL53L0X tof;
constexpr uint8_t TOF_ADDRESS = 0x29;
constexpr uint8_t TOF_MODEL_ID = 0xEE;
constexpr uint8_t TOF_RANGE_COMPLETE = 11;
constexpr int TOF_MAX_RANGE_MM = 2000;
constexpr uint16_t TOF_INIT_TIMEOUT_MS = 250;
enum class TofStartup { WaitingForStop, Scheduled, Attempted };
TofStartup tofStartup = TofStartup::WaitingForStop;
unsigned long tofScheduledAt = 0;
constexpr unsigned long TOF_START_AFTER_STOP_MS = 250;

bool tofInitialized = false;
int tofProbeWriteStatus = -1;
int tofModelId = -1;
int tofDriverI2cStatus = -1;
bool tofStarted = false;
int tofI2cStatus = 0;
int tofDeviceStatus = -1;
unsigned long tofReportAt = 0;
bool rangeValid = false;
int tofHold = 0;
int tofClearSamples = 0;
unsigned long rangeAt = 0;
unsigned long pollAt = 0;
int rangeMM = 0;

// 0은 정지·완료, 1은 구동 중, 음수는 저장된 고장 상태
int state = 0;
int mode = 0;
int goal = 0;

unsigned long l0 = 0;
unsigned long r0 = 0;
unsigned long prevL = 0;
unsigned long prevR = 0;
unsigned long lastL = 0;
unsigned long lastR = 0;
unsigned long heartbeat = 0;
unsigned long started = 0;
unsigned long controlAt = 0;
unsigned long stoppedAt = 0;

void wheel(int a, int b, int p) {
  p = constrain(p, -255, 255);

  if (p < 0) {
    analogWrite(b, 255);
    analogWrite(a, 255 + p);
  } else {
    analogWrite(a, 255);
    analogWrite(b, 255 - p);
  }
}

void motors(int l, int r) {
  wheel(LI1, LI2, l * LEFT_FORWARD_SIGN);
  wheel(RI1, RI2, r * RIGHT_FORWARD_SIGN);
}

void halt(int reason) {
  motors(0, 0);
  state = reason;
  stoppedAt = millis();
}

int readTofRegisters(uint8_t firstRegister, uint8_t *bytes, size_t count) {
  Wire.beginTransmission(TOF_ADDRESS);
  Wire.write(firstRegister);
  const int writeStatus = Wire.endTransmission();
  if (writeStatus != 0) return writeStatus;
  if (Wire.requestFrom(TOF_ADDRESS, count, true) != count) return -1;

  for (size_t index = 0; index < count; ++index) {
    const int value = Wire.read();
    if (value < 0) return -1;
    bytes[index] = static_cast<uint8_t>(value);
  }
  return 0;
}

bool tofRangeFresh() {
  return rangeValid && millis() - rangeAt < TOF_MAX_AGE_MS;
}

void waitForTofSamples() {
  rangeValid = false;
  tofClearSamples = 0;
  if (tofHold == 0) tofHold = TOF_SAMPLE_WAIT;
}

void rangePoll() {
  if (!ROVER_TOF_ENABLED || !tofStarted || millis() - pollAt < 10) return;
  pollAt = millis();

  uint8_t interruptStatus;
  const int irqReadStatus = readTofRegisters(VL53L0X::RESULT_INTERRUPT_STATUS, &interruptStatus, 1);
  if (irqReadStatus != 0) {
    tofI2cStatus = irqReadStatus;
    tofDeviceStatus = -1;
    waitForTofSamples();
    return;
  }
  if ((interruptStatus & 0x07) == 0) return;

  uint8_t result[12];
  tofI2cStatus = readTofRegisters(VL53L0X::RESULT_RANGE_STATUS, result, sizeof(result));
  if (tofI2cStatus != 0) {
    tofDeviceStatus = -1;
    waitForTofSamples();
    return;
  }

  // 거리와 장치 상태를 같은 결과 블록에서 가져온다.
  tofDeviceStatus = (result[0] >> 3) & 0x0F;
  rangeMM = (static_cast<int>(result[10]) << 8) | result[11];
  tof.writeReg(VL53L0X::SYSTEM_INTERRUPT_CLEAR, 0x01);
  tofI2cStatus = tof.last_status;
  if (tofI2cStatus != 0 || tofDeviceStatus != TOF_RANGE_COMPLETE ||
      rangeMM <= 0 || rangeMM > TOF_MAX_RANGE_MM) {
    waitForTofSamples();
    return;
  }

  if (!tofRangeFresh()) waitForTofSamples();
  rangeValid = true;
  rangeAt = millis();
  if (rangeMM <= TOF_STOP_MM) {
    tofHold = TOF_WAIT;
    tofClearSamples = 0;
  } else if (tofHold != 0) {
    if (rangeMM < TOF_RESUME_MM) {
      tofClearSamples = 0;
    } else if (tofClearSamples < TOF_CLEAR_SAMPLES) {
      ++tofClearSamples;
    }
  }
}

int safety() {
  if (!ROVER_TOF_ENABLED) return 0;
  if (!tofStarted) return tofStartup == TofStartup::Attempted ? -5 : TOF_SAMPLE_WAIT;
  if (!tofRangeFresh()) waitForTofSamples();
  return tofHold;
}

// 모터가 정지해 있을 때만 App Lab 시리얼 모니터에 거리 상태를 표시한다.
void reportTof() {
  if (!ROVER_TOF_ENABLED || tofStartup != TofStartup::Attempted ||
      state == 1 || millis() - tofReportAt < 1000) return;
  tofReportAt = millis();

  if (!tofStarted) {
    if (tofInitialized) {
      Monitor.print("ToF continuous_start_failed driver=Pololu i2c_status=");
      Monitor.println(tofDriverI2cStatus);
    } else {
      Monitor.print("ToF init_failed driver=Pololu bus=Wire address=0x29 probe_status=");
      Monitor.print(tofProbeWriteStatus);
      Monitor.print(" model_id=");
      Monitor.print(tofModelId);
      Monitor.print(" driver_last_i2c=");
      Monitor.println(tofDriverI2cStatus);
    }
    return;
  }

  Monitor.print("ToF distance_mm=");
  Monitor.print(tofDeviceStatus < 0 || rangeMM > TOF_MAX_RANGE_MM ? -1 : rangeMM);
  Monitor.print(" device_status=");
  Monitor.print(tofDeviceStatus);
  Monitor.print(" i2c_status=");
  Monitor.print(tofI2cStatus);
  Monitor.print(" check=");
  Monitor.print(safety());
  Monitor.print(" mcu_state=");
  Monitor.println(state);
}

// m=1 전진, m=2 시계 회전, m=3 반시계 회전
// n은 각 바퀴가 채울 상승 에지 펄스 수
int roverStep(int m, int n) {
  if (state < 0) return state;

  if (state == 1) {
    halt(-7);
    return state;
  }

  if (m < 1 || m > 3 || n < 1 || n > (m == 1 ? 8 : 2)) {
    halt(-7);
    return state;
  }

  const int tofStatus = safety();
  if (tofStatus > 0) return tofStatus;

  if (millis() - stoppedAt < 200) {
    halt(-8);
    return state;
  }

  if (tofStatus < 0) {
    halt(tofStatus);
    return state;
  }

  snapshot(l0, r0);
  prevL = prevR = 0;
  lastL = lastR = heartbeat = started = millis();

  mode = m;
  goal = n;
  state = 1;
  controlAt = millis() - CONTROL_MS;
  return state;
}

int roverPoll() {
  heartbeat = millis();
  if (state < 0) return state;
  const int tofStatus = safety();
  if (tofStatus < 0) {
    halt(tofStatus);
  } else if (tofStatus > 0) {
    if (state == 1) {
      halt(0);
      return tofStatus;
    }
    if (tofClearSamples < TOF_CLEAR_SAMPLES || !tofRangeFresh()) {
      return tofStatus;
    }
    // poll은 해제만 알린다. 새 관측을 확인한 PC의 다음 step에서 구동한다.
    tofHold = 0;
  }
  return state;
}

int roverStop() {
  if (state >= 0) {
    halt(0);
  } else {
    motors(0, 0);
  }
  if (ROVER_TOF_ENABLED && tofStartup == TofStartup::WaitingForStop) {
    tofScheduledAt = millis();
    tofStartup = TofStartup::Scheduled;
  }
  return state;
}

// 도착 알림은 정상 정지 상태에서만 예약한다.
int roverArrived() {
  if (state != 0) return state < 0 ? state : -7;
  arrivalBeepStartedAt = millis();
  arrivalBeepActive = true;
  digitalWrite(BUZZER_PIN, HIGH);
  return 0;
}

// 120ms 소리 → 100ms 쉼 → 120ms 소리. 제어 루프를 막지 않는다.
void updateArrivalBeep() {
  if (!arrivalBeepActive) return;
  unsigned long elapsed = millis() - arrivalBeepStartedAt;
  bool soundOn = elapsed < 120 || (elapsed >= 220 && elapsed < 340);
  digitalWrite(BUZZER_PIN, soundOn ? HIGH : LOW);
  if (elapsed >= 340) arrivalBeepActive = false;
}

void control() {
  if (state != 1) return;

  unsigned long now = millis();

  if (now - heartbeat > HEARTBEAT_MS) {
    halt(-3);
    return;
  }

  const int tofStatus = safety();
  if (tofStatus != 0) {
    halt(tofStatus > 0 ? 0 : tofStatus);
    return;
  }

  if (now - started > JOB_MS) {
    halt(-6);
    return;
  }

  if (now - controlAt < CONTROL_MS) return;
  controlAt = now;

  unsigned long l, r;
  snapshot(l, r);
  l -= l0;
  r -= r0;

  if (l != prevL) {
    lastL = now;
    prevL = l;
  }

  if (r != prevR) {
    lastR = now;
    prevR = r;
  }

  if ((l < (unsigned long)goal && now - lastL > STALL_MS) ||
      (r < (unsigned long)goal && now - lastR > STALL_MS)) {
    halt(-9);
    return;
  }

  // 양쪽 목표 도달을 먼저 확인한다.
  if (l >= (unsigned long)goal && r >= (unsigned long)goal) {
    halt(0);
    return;
  }

  // 목표를 넘긴 펄스는 좌우 진행 오차에서 제외한다.
  unsigned long rawL = l;
  unsigned long rawR = r;
  l = min(l, (unsigned long)goal);
  r = min(r, (unsigned long)goal);

  if (abs((long)l - (long)r) > 3) {
    halt(-10);
    Monitor.print("ENC mismatch L=");
    Monitor.print(rawL);
    Monitor.print(" R=");
    Monitor.println(rawR);
    return;
  }

  int base = mode == 1 ? FORWARD_PWM : TURN_PWM;

  if (mode == 1 && goal - (int)min(l, r) <= 2) {
    base = TURN_PWM;
  }

  int limit = MAX_PWM;
  if (mode != 1 && goal == 1) {
    base = FINE_TURN_PWM;
    limit = FINE_TURN_PWM;
  }

  int correction = lroundf(KP * ((long)l - (long)r));

  // 목표를 채운 바퀴는 먼저 제동한다.
  int lp = l >= (unsigned long)goal
    ? 0
    : constrain(base - correction, MIN_PWM, limit);

  int rp = r >= (unsigned long)goal
    ? 0
    : constrain(base + correction, MIN_PWM, limit);

  if (mode == 2) rp = -rp;
  if (mode == 3) lp = -lp;

  motors(lp, rp);
}

bool initializeTof() {
  Wire.begin();
  uint8_t modelId;
  tofProbeWriteStatus = readTofRegisters(VL53L0X::IDENTIFICATION_MODEL_ID, &modelId, 1);
  if (tofProbeWriteStatus != 0) return false;
  tofModelId = modelId;
  if (tofModelId != TOF_MODEL_ID) return false;

  tof.setTimeout(TOF_INIT_TIMEOUT_MS);
  tofInitialized = tof.init();
  tofDriverI2cStatus = tof.last_status;
  if (!tofInitialized || tofDriverI2cStatus != 0) return false;
  tof.startContinuous(50);
  tofDriverI2cStatus = tof.last_status;
  return tofDriverI2cStatus == 0;
}

// Python의 첫 정지 응답을 보낸 뒤 정지 상태에서만 센서를 초기화한다.
void startTofAfterStop() {
  if (tofStartup != TofStartup::Scheduled ||
      millis() - tofScheduledAt < TOF_START_AFTER_STOP_MS) return;
  Monitor.println("ToF starting after MCU stop reply (Pololu)");
  tofStarted = initializeTof();
  tofStartup = TofStartup::Attempted;
}

void setup() {
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);


  const int pins[] = {LI1, LI2, RI1, RI2};
  for (int pin : pins) {
    pinMode(pin, OUTPUT);
  }

  analogWriteResolution(8);
  motors(0, 0);

  pinMode(LE, INPUT);
  pinMode(RE, INPUT);
  attachInterrupt(digitalPinToInterrupt(LE), onL, RISING);
  attachInterrupt(digitalPinToInterrupt(RE), onR, RISING);

  stoppedAt = millis();
  Bridge.begin();
  Monitor.begin();
  Bridge.provide_safe("encoder_step", roverStep);
  Bridge.provide_safe("encoder_poll", roverPoll);
  Bridge.provide_safe("encoder_stop", roverStop);
  Bridge.provide_safe("rover_arrived", roverArrived);
}

void loop(){
  updateArrivalBeep();
  startTofAfterStop();
  control();
  rangePoll();
  control();
  reportTof();
  delay(1);
}
