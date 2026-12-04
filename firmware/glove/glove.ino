#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

// ==========================================
// CONFIGURATION
// ==========================================

const int SDA_PIN = 4;
const int SCL_PIN = 5;

const uint8_t TCA_ADDRESS = 0x70;
const uint8_t MPU_ADDRESS = 0x68;

const uint32_t SAMPLE_INTERVAL_US = 20000;
const uint32_t COMMAND_TIMEOUT_MS = 250;
const uint32_t SEND_INTERVAL_MS = 50;

const float ACC_SCALE = 16384.0f;
const float GYRO_SCALE = 131.0f;

// Output order expected by Python:
// Thumb, Index, Middle, Hand
//
// Change these if your physical multiplexer
// wiring uses different channels.

const uint8_t SENSOR_CHANNELS[4] = {
    0, // Thumb
    1, // Index
    2, // Middle
    3  // Back of hand
};

// ESP-NOW broadcast address.
// Replace with the robot MAC address if desired.

uint8_t robotAddress[] = {
    0xFF, 0xFF, 0xFF,
    0xFF, 0xFF, 0xFF
};

// ==========================================
// DATA STRUCTURES
// ==========================================

struct Message
{
    char command;
};

struct IMUData
{
    float ax;
    float ay;
    float az;

    float gx;
    float gy;
    float gz;
};

IMUData imuData[4];

char currentCommand = 'x';

uint32_t lastCommandReceived = 0;
uint32_t lastCommandSent = 0;
uint32_t lastSample = 0;

bool espNowReady = false;

// ==========================================
// MULTIPLEXER
// ==========================================

bool selectChannel(uint8_t channel)
{
    if (channel > 7)
        return false;

    Wire.beginTransmission(TCA_ADDRESS);
    Wire.write(1 << channel);

    return Wire.endTransmission() == 0;
}

// ==========================================
// MPU6050 REGISTER ACCESS
// ==========================================

bool writeRegister(uint8_t reg, uint8_t value)
{
    Wire.beginTransmission(MPU_ADDRESS);
    Wire.write(reg);
    Wire.write(value);

    return Wire.endTransmission() == 0;
}

bool initialiseIMU(uint8_t channel)
{
    if (!selectChannel(channel))
        return false;

    // Wake sensor and select clock source.
    if (!writeRegister(0x6B, 0x01))
        return false;

    delay(50);

    // Digital low-pass filter configuration.
    if (!writeRegister(0x1A, 0x03))
        return false;

    // Internal sample rate: 50 Hz.
    if (!writeRegister(0x19, 19))
        return false;

    // Gyroscope range: +/- 250 deg/s.
    if (!writeRegister(0x1B, 0x00))
        return false;

    // Accelerometer range: +/- 2 g.
    if (!writeRegister(0x1C, 0x00))
        return false;

    return true;
}

int16_t readInt16()
{
    uint8_t highByte = Wire.read();
    uint8_t lowByte = Wire.read();

    return static_cast<int16_t>(
        (static_cast<uint16_t>(highByte) << 8)
        | lowByte
    );
}

// ==========================================
// SENSOR ACQUISITION
// ==========================================

bool readIMU(uint8_t channel, IMUData &data)
{
    if (!selectChannel(channel))
        return false;

    Wire.beginTransmission(MPU_ADDRESS);
    Wire.write(0x3B);

    if (Wire.endTransmission(false) != 0)
        return false;

    uint8_t received =
        Wire.requestFrom(
            static_cast<uint8_t>(MPU_ADDRESS),
            static_cast<uint8_t>(14)
        );

    if (received != 14)
    {
        while (Wire.available())
            Wire.read();

        return false;
    }

    int16_t rawAX = readInt16();
    int16_t rawAY = readInt16();
    int16_t rawAZ = readInt16();

    // Temperature register: not used.
    readInt16();

    int16_t rawGX = readInt16();
    int16_t rawGY = readInt16();
    int16_t rawGZ = readInt16();

    data.ax = rawAX / ACC_SCALE;
    data.ay = rawAY / ACC_SCALE;
    data.az = rawAZ / ACC_SCALE;

    data.gx = rawGX / GYRO_SCALE;
    data.gy = rawGY / GYRO_SCALE;
    data.gz = rawGZ / GYRO_SCALE;

    return true;
}

bool readAllIMUs()
{
    for (int i = 0; i < 4; i++)
    {
        if (!readIMU(
                SENSOR_CHANNELS[i],
                imuData[i]))
        {
            return false;
        }
    }

    return true;
}

// ==========================================
// CSV DATA TRANSMISSION
// ==========================================

void sendIMUData()
{
    for (int i = 0; i < 4; i++)
    {
        Serial.print(imuData[i].ax, 4);
        Serial.print(',');

        Serial.print(imuData[i].ay, 4);
        Serial.print(',');

        Serial.print(imuData[i].az, 4);
        Serial.print(',');

        Serial.print(imuData[i].gx, 3);
        Serial.print(',');

        Serial.print(imuData[i].gy, 3);
        Serial.print(',');

        Serial.print(imuData[i].gz, 3);

        if (i < 3)
            Serial.print(',');
    }

    Serial.println();
}

// ==========================================
// ESP-NOW
// ==========================================

bool initialiseESPNow()
{
    WiFi.mode(WIFI_STA);
    WiFi.disconnect();

    if (esp_wifi_set_channel(
            1,
            WIFI_SECOND_CHAN_NONE) != ESP_OK)
    {
        return false;
    }

    if (esp_now_init() != ESP_OK)
        return false;

    esp_now_peer_info_t peerInfo = {};

    memcpy(
        peerInfo.peer_addr,
        robotAddress,
        6
    );

    peerInfo.channel = 1;
    peerInfo.encrypt = false;
    peerInfo.ifidx = WIFI_IF_STA;

    return esp_now_add_peer(&peerInfo) == ESP_OK;
}

void sendCommand(char command)
{
    if (!espNowReady)
        return;

    Message message;
    message.command = command;

    esp_now_send(
        robotAddress,
        reinterpret_cast<uint8_t *>(&message),
        sizeof(message)
    );

    lastCommandSent = millis();
}

bool validCommand(char command)
{
    switch (command)
    {
        case 'w':
        case 's':
        case 'a':
        case 'd':
        case 'q':
        case 'e':
        case 'z':
        case 'c':
        case 'x':
            return true;

        default:
            return false;
    }
}

// ==========================================
// RECEIVE COMMANDS FROM PYTHON
// ==========================================

void readSerialCommands()
{
    while (Serial.available())
    {
        char incoming = Serial.read();

        if (!validCommand(incoming))
            continue;

        lastCommandReceived = millis();

        if (incoming != currentCommand)
        {
            currentCommand = incoming;
            sendCommand(currentCommand);
        }
    }
}

// ==========================================
// COMMAND SAFETY
// ==========================================

void updateCommand()
{
    uint32_t now = millis();

    // Stop if Python stops communicating.
    if (now - lastCommandReceived >
        COMMAND_TIMEOUT_MS)
    {
        if (currentCommand != 'x')
        {
            currentCommand = 'x';
            sendCommand('x');
        }
    }

    // Periodically repeat the current command.
    if (now - lastCommandSent >=
        SEND_INTERVAL_MS)
    {
        sendCommand(currentCommand);
    }
}

// ==========================================
// SETUP
// ==========================================

void setup()
{
    Serial.begin(115200);

    Wire.begin(SDA_PIN, SCL_PIN);
    Wire.setClock(400000);
    Wire.setTimeOut(10);

    delay(200);

    espNowReady = initialiseESPNow();

    if (!espNowReady)
    {
        Serial.println("# ESP-NOW init failed");
    }

    bool sensorsReady = true;

    for (int i = 0; i < 4; i++)
    {
        if (!initialiseIMU(SENSOR_CHANNELS[i]))
        {
            Serial.print("# IMU failed: ");
            Serial.println(i);

            sensorsReady = false;
        }
    }

    if (!sensorsReady)
    {
        while (true)
        {
            sendCommand('x');
            delay(100);
        }
    }

    currentCommand = 'x';

    sendCommand('x');

    lastSample = micros();
    lastCommandReceived = millis();
}

// ==========================================
// MAIN LOOP
// ==========================================

void loop()
{
    readSerialCommands();
    updateCommand();

    uint32_t now = micros();

    if (now - lastSample >= SAMPLE_INTERVAL_US)
    {
        lastSample += SAMPLE_INTERVAL_US;

        // Avoid rapid catch-up sampling
        // if a previous acquisition overran.
        if (now - lastSample >= SAMPLE_INTERVAL_US)
        {
            lastSample = now;
        }

        if (readAllIMUs())
        {
            sendIMUData();
        }
        else
        {
            // Do not transmit incomplete packets.
            currentCommand = 'x';
            sendCommand('x');
        }
    }
}