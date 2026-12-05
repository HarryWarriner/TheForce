
#include <Wire.h>

// ==========================================
// CONFIGURATION
// ==========================================

#define SDA_PIN 4
#define SCL_PIN 5

#define TCA_ADDR 0x70
#define MPU_ADDR 0x68

#define NUM_IMUS 4

// TCA9548A channels:
// 0 = Index
// 1 = Middle
// 2 = Thumb
// 3 = Hand

const uint8_t IMU_CHANNELS[NUM_IMUS] = {
  0, 1, 2, 3
};

// Serial output frequency
const unsigned long SAMPLE_INTERVAL = 20; // 50 Hz

unsigned long lastSample = 0;


// ==========================================
// SELECT MULTIPLEXER CHANNEL
// ==========================================

bool selectChannel(uint8_t channel) {

  if (channel > 7) return false;

  Wire.beginTransmission(TCA_ADDR);
  Wire.write(1 << channel);

  return Wire.endTransmission() == 0;
}


// ==========================================
// MPU6050 REGISTER FUNCTIONS
// ==========================================

bool writeMPU(uint8_t reg, uint8_t value) {

  Wire.beginTransmission(MPU_ADDR);

  Wire.write(reg);
  Wire.write(value);

  return Wire.endTransmission() == 0;
}


// ==========================================
// INITIALISE MPU6050
// ==========================================

bool initMPU(uint8_t channel) {

  if (!selectChannel(channel)) {
    return false;
  }

  // Wake up MPU6050
  if (!writeMPU(0x6B, 0x00)) {
    return false;
  }

  delay(100);

  // Accelerometer range: +/- 2g
  if (!writeMPU(0x1C, 0x00)) {
    return false;
  }

  // Gyroscope range: +/- 250 deg/s
  if (!writeMPU(0x1B, 0x00)) {
    return false;
  }

  // Digital low-pass filter
  if (!writeMPU(0x1A, 0x03)) {
    return false;
  }

  return true;
}


// ==========================================
// READ MPU6050
// ==========================================

bool readMPU(
  uint8_t channel,
  float &ax,
  float &ay,
  float &az,
  float &gx,
  float &gy,
  float &gz
) {

  if (!selectChannel(channel)) {
    return false;
  }

  // Start at ACCEL_XOUT_H
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);

  if (Wire.endTransmission(false) != 0) {
    return false;
  }

  // 14 bytes:
  // AX AY AZ TEMP GX GY GZ
  if (Wire.requestFrom(
      (uint8_t)MPU_ADDR,
      (uint8_t)14
    ) != 14) {
    return false;
  }

  int16_t rawAX = (int16_t)(
    (Wire.read() << 8) | Wire.read()
  );

  int16_t rawAY = (int16_t)(
    (Wire.read() << 8) | Wire.read()
  );

  int16_t rawAZ = (int16_t)(
    (Wire.read() << 8) | Wire.read()
  );

  // Skip temperature
  Wire.read();
  Wire.read();

  int16_t rawGX = (int16_t)(
    (Wire.read() << 8) | Wire.read()
  );

  int16_t rawGY = (int16_t)(
    (Wire.read() << 8) | Wire.read()
  );

  int16_t rawGZ = (int16_t)(
    (Wire.read() << 8) | Wire.read()
  );

  // Convert accelerometer to g
  ax = rawAX / 16384.0f;
  ay = rawAY / 16384.0f;
  az = rawAZ / 16384.0f;

  // Convert gyroscope to deg/s
  gx = rawGX / 131.0f;
  gy = rawGY / 131.0f;
  gz = rawGZ / 131.0f;

  return true;
}


// ==========================================
// SETUP
// ==========================================

void setup() {

  Serial.begin(115200);

  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(400000);

  delay(500);

  // Initialise all four sensors
  for (int i = 0; i < NUM_IMUS; i++) {

    bool success = initMPU(IMU_CHANNELS[i]);

    // Diagnostics go to stderr-style debug output
    // only if enabled separately. The normal serial
    // stream remains CSV for Python.
    if (!success) {
      // Sensor will be retried in loop
    }
  }
}


// ==========================================
// MAIN LOOP
// ==========================================

void loop() {

  unsigned long now = millis();

  if (now - lastSample < SAMPLE_INTERVAL) {
    return;
  }

  lastSample = now;

  float readings[NUM_IMUS][6];

  // Read all four IMUs
  for (int i = 0; i < NUM_IMUS; i++) {

    float ax, ay, az;
    float gx, gy, gz;

    bool success = readMPU(
      IMU_CHANNELS[i],
      ax, ay, az,
      gx, gy, gz
    );

    if (success) {

      readings[i][0] = ax;
      readings[i][1] = ay;
      readings[i][2] = az;

      readings[i][3] = gx;
      readings[i][4] = gy;
      readings[i][5] = gz;

    } else {

      // Retry initialization for failed sensors
      initMPU(IMU_CHANNELS[i]);

      // Mark failed readings as NaN.
      // Python should reject incomplete frames.
      for (int j = 0; j < 6; j++) {
        readings[i][j] = NAN;
      }
    }
  }

  // ========================================
  // OUTPUT CSV: 24 VALUES
  // ========================================

  // Order:
  // Index, Middle, Thumb, Hand
  //
  // Each:
  // AX, AY, AZ, GX, GY, GZ

  for (int i = 0; i < NUM_IMUS; i++) {

    for (int j = 0; j < 6; j++) {

      Serial.print(readings[i][j], 4);

      if (!(i == NUM_IMUS - 1 && j == 5)) {
        Serial.print(",");
      }
    }
  }

  Serial.println();
}
