#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <SCServo.h>
#include <math.h>

// ==========================================
// CONFIGURATION
// ==========================================

const int RX_PIN = 16;
const int TX_PIN = 17;

const int SERVO_BAUD = 1000000;

const uint8_t MOTOR_IDS[3] = {1, 2, 3};

const int MOTOR_SPEED = 1500;
const int MOTOR_ACCELERATION = 30;

// Change individual signs if a motor
// rotates in the wrong direction.

const int MOTOR_SIGN[3] = {
    1,
    1,
    1
};

// Rolling directions of the omni wheels.

const float WHEEL_ANGLES[3] = {
    90.0f,
    210.0f,
    330.0f
};

const uint32_t TIMEOUT_MS = 300;

// ==========================================
// SERVO CONTROLLER
// ==========================================

SMS_STS servo;

bool motorsReady = false;

// ==========================================
// ESP-NOW MESSAGE
// ==========================================

struct Message
{
    char command;
};

volatile char currentCommand = 'x';
volatile uint32_t lastReceived = 0;
volatile bool receivedPacket = false;

portMUX_TYPE commandLock =
    portMUX_INITIALIZER_UNLOCKED;

char previousCommand = '\0';

// ==========================================
// COMMAND VALIDATION
// ==========================================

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
// ESP-NOW RECEIVE CALLBACK
// ==========================================

void onReceive(
    const esp_now_recv_info_t *info,
    const uint8_t *data,
    int len)
{
    if (len != sizeof(Message))
        return;

    Message incoming;

    memcpy(
        &incoming,
        data,
        sizeof(incoming)
    );

    char command = incoming.command;

    if (!validCommand(command))
        command = 'x';

    portENTER_CRITICAL(&commandLock);

    currentCommand = command;
    lastReceived = millis();
    receivedPacket = true;

    portEXIT_CRITICAL(&commandLock);
}

// ==========================================
// MOTOR CONTROL
// ==========================================

void setMotorSpeed(int motor, int speed)
{
    if (motor < 0 || motor >= 3)
        return;

    speed = constrain(
        speed,
        -MOTOR_SPEED,
        MOTOR_SPEED
    );

    speed *= MOTOR_SIGN[motor];

    servo.WriteSpe(
        MOTOR_IDS[motor],
        speed,
        MOTOR_ACCELERATION
    );
}

void stopMotors()
{
    for (int i = 0; i < 3; i++)
    {
        setMotorSpeed(i, 0);
    }
}

// ==========================================
// OMNIDIRECTIONAL KINEMATICS
// ==========================================

void drive(float vx, float vy)
{
    if (!motorsReady)
        return;

    // vx: positive = right
    // vy: positive = forward

    float magnitude = sqrt(
        vx * vx + vy * vy
    );

    // Prevent diagonal commands from
    // requesting a greater linear speed.

    if (magnitude > 1.0f)
    {
        vx /= magnitude;
        vy /= magnitude;
    }

    float wheelSpeeds[3];

    for (int i = 0; i < 3; i++)
    {
        float angle =
            WHEEL_ANGLES[i] * DEG_TO_RAD;

        wheelSpeeds[i] =
            vx * cos(angle)
            + vy * sin(angle);
    }

    for (int i = 0; i < 3; i++)
    {
        int speed = roundf(
            wheelSpeeds[i] * MOTOR_SPEED
        );

        setMotorSpeed(i, speed);
    }
}

// ==========================================
// MOVEMENT COMMAND MAPPING
// ==========================================

void executeCommand(char command)
{
    if (!motorsReady)
    {
        stopMotors();
        return;
    }

    switch (command)
    {
        case 'w':
            drive(0, 1);
            Serial.println("FORWARD");
            break;

        case 's':
            drive(0, -1);
            Serial.println("BACKWARD");
            break;

        case 'a':
            drive(-1, 0);
            Serial.println("LEFT");
            break;

        case 'd':
            drive(1, 0);
            Serial.println("RIGHT");
            break;

        case 'q':
            drive(-1, 1);
            Serial.println("FORWARD LEFT");
            break;

        case 'e':
            drive(1, 1);
            Serial.println("FORWARD RIGHT");
            break;

        case 'z':
            drive(-1, -1);
            Serial.println("BACKWARD LEFT");
            break;

        case 'c':
            drive(1, -1);
            Serial.println("BACKWARD RIGHT");
            break;

        case 'x':
        default:
            stopMotors();
            Serial.println("STOP");
            break;
    }
}

// ==========================================
// MOTOR INITIALISATION
// ==========================================

bool initialiseMotors()
{
    Serial2.begin(
        SERVO_BAUD,
        SERIAL_8N1,
        RX_PIN,
        TX_PIN
    );

    servo.pSerial = &Serial2;

    delay(200);

    bool allReady = true;

    for (int i = 0; i < 3; i++)
    {
        int id = MOTOR_IDS[i];

        if (servo.Ping(id) < 0)
        {
            Serial.print("Motor not found: ");
            Serial.println(id);

            allReady = false;
            continue;
        }

        // Configure continuous rotation mode.

        if (servo.WheelMode(id) <= 0)
        {
            Serial.print("Wheel mode failed: ");
            Serial.println(id);

            allReady = false;
            continue;
        }

        servo.WriteSpe(id, 0, 0);

        Serial.print("Motor ready: ");
        Serial.println(id);
    }

    stopMotors();

    return allReady;
}

// ==========================================
// ESP-NOW INITIALISATION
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
    {
        return false;
    }

    if (esp_now_register_recv_cb(
            onReceive) != ESP_OK)
    {
        return false;
    }

    return true;
}

// ==========================================
// SETUP
// ==========================================

void setup()
{
    Serial.begin(115200);

    delay(500);

    motorsReady = initialiseMotors();

    if (!motorsReady)
    {
        Serial.println(
            "Motor initialisation failed"
        );

        stopMotors();
        return;
    }

    if (!initialiseESPNow())
    {
        Serial.println(
            "ESP-NOW initialisation failed"
        );

        motorsReady = false;
        stopMotors();
        return;
    }

    stopMotors();

    Serial.println("Robot ready!");

    Serial.print("Robot MAC address: ");
    Serial.println(WiFi.macAddress());
}

// ==========================================
// MAIN LOOP
// ==========================================

void loop()
{
    if (!motorsReady)
    {
        stopMotors();
        delay(100);
        return;
    }

    char command;
    uint32_t packetTime;
    bool packetAvailable;

    portENTER_CRITICAL(&commandLock);

    command = currentCommand;
    packetTime = lastReceived;
    packetAvailable = receivedPacket;

    portEXIT_CRITICAL(&commandLock);

    // Communication fail-safe.

    if (!packetAvailable ||
        millis() - packetTime > TIMEOUT_MS)
    {
        command = 'x';
    }

    // Only update motors when the
    // requested movement changes.

    if (command != previousCommand)
    {
        previousCommand = command;

        executeCommand(command);
    }

    delay(5);
}