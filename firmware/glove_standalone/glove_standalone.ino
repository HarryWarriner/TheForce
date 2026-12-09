#include <Wire.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include "ControlLogic.h"
#include "StatusLED.h"
constexpr int SDA_PIN = 4, SCL_PIN = 5, BUTTON_PIN = 6; // verify GPIO6 is free on your S3
constexpr uint8_t MUX = 0x70, MPU = 0x68;
constexpr uint32_t PERIOD = 20000, TIMEOUT = 250000;
uint8_t peer[] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff}; // match receiver; broadcast is unencrypted
Calibration cal;
Fusion fusion;
Control ctrl;
bool radioOK = false, sensorsOK = false, ready = false;
uint32_t nextSample = 0, lastGood = 0, lastTx = 0, seq = 0;
char command = 'x';
// Human-readable status by default. Send T to toggle raw telemetry.
bool rawTelemetry = false;
const char *fault = "NONE";
char imuFault[120] = {};
bool imuFail(int i, const char *stage, int detail)
{
    snprintf(imuFault, sizeof(imuFault), "IMU %d (%s): %s (%d)", i, i == 0 ? "THUMB" : i == 1 ? "INDEX"
                                                                                   : i == 2   ? "MIDDLE"
                                                                                              : "HAND",
             stage, detail);
    return false;
}
const char *notice = "Boot";
uint32_t lastStatus = 0;
char previousStatus[128] = {};
char telemetry[768];
int pending = 0, offset = 0;
void flushTelemetry()
{
    if (!Serial)
    {
        pending = offset = 0;
        return;
    }
    int n = std::min(pending - offset, Serial.availableForWrite());
    if (n > 0)
        offset += Serial.write((uint8_t *)telemetry + offset, n);
    if (offset >= pending)
        pending = offset = 0;
}
bool selectIMU(int i)
{
    Wire.beginTransmission(MUX);
    Wire.write(uint8_t(1 << i));
    return Wire.endTransmission() == 0;
}
bool regWrite(uint8_t r, uint8_t v)
{
    Wire.beginTransmission(MPU);
    Wire.write(r);
    Wire.write(v);
    return Wire.endTransmission() == 0;
}
bool initSensors()
{
    for (int i = 0; i < 4; i++)
    {
        if (!selectIMU(i))
            return imuFail(i, "MUX_SELECT", 0);
        if (!regWrite(0x6B, 1))
            return imuFail(i, "WAKE_FAILED", 0);
        delay(100);
        const uint8_t regs[] = {0x1A, 0x19, 0x1B, 0x1C};
        const uint8_t vals[] = {3, 19, 16, 0};
        for (int j = 0; j < 4; j++)
            if (!regWrite(regs[j], vals[j]))
                return imuFail(i, "CONFIG_REGISTER", regs[j]);
    }
    return true;
}
int16_t read16()
{
    uint16_t h = Wire.read(), l = Wire.read();
    return int16_t((h << 8) | l);
}
bool readSample(Sample &s)
{
    for (int i = 0; i < 4; i++)
    {
        if (!selectIMU(i))
            return imuFail(i, "MUX_SELECT", 0);
        Wire.beginTransmission(MPU);
        Wire.write(0x3B);
        int err = Wire.endTransmission(false);
        if (err != 0)
            return imuFail(i, "REGISTER_READ", err);
        int n = Wire.requestFrom(MPU, uint8_t(14));
        if (n != 14)
        {
            while (Wire.available())
                Wire.read();
            return imuFail(i, "BYTES_RECEIVED_EXPECTED_14", n);
        }
        int16_t ax = read16(), ay = read16(), az = read16();
        read16();
        int16_t gx = read16(), gy = read16(), gz = read16();
        s.a[i] = {ax / 16384., ay / 16384., az / 16384.};
        s.g[i] = {gx / 32.8, gy / 32.8, gz / 32.8};
        if (abs(int(gx)) >= 32760 || abs(int(gy)) >= 32760 || abs(int(gz)) >= 32760)
        {
            snprintf(imuFault, sizeof(imuFault), "IMU %d GYRO_SATURATION raw=(%d,%d,%d)", i, gx, gy, gz);
            return false;
        }
    }
    return true;
}
void sendCommand(char c)
{
    if (radioOK)
    {
        if (esp_now_send(peer, reinterpret_cast<uint8_t *>(&c), 1) != ESP_OK)
        {
            ctrl.armed = false;
            command = 'x';
            notice = "Radio send failed; disarmed";
        }
    }
    lastTx = micros();
}
void stopNow()
{
    ctrl.armed = false;
    command = 'x';
    if (micros() - lastTx >= 5000)
        sendCommand('x');
}
void restart()
{
    stopNow();
    ctrl.reset();
    ready = false;
    cal.restart();
    sensorsOK = initSensors();
    fault = sensorsOK ? "NONE" : imuFault;
    notice = "Calibration restarted";
}
void press()
{
    if (!sensorsOK)
    {
        restart();
        return;
    }
    if (!ready)
    {
        cal.advance();
        return;
    }
    if (ctrl.armed)
    {
        stopNow();
        notice = "Disarmed";
    }
    else
    {
        if (ctrl.arm())
            notice = "Armed";
        else
            notice = "Open hand before arming";
    }
}
// Button to GND, internal pull-up. A press immediately inhibits motion if armed.
void button()
{
    static bool raw = false, stable = false, held = false, wasArmed = false;
    static uint32_t change = 0, start = 0;
    bool b = digitalRead(BUTTON_PIN) == LOW;
    uint32_t now = millis();
    if (b != raw)
    {
        raw = b;
        change = now;
        if (b && ctrl.armed)
        {
            stopNow();
            notice = "Button disarmed";
            wasArmed = true;
        }
    }
    if (now - change >= 30 && stable != raw)
    {
        stable = raw;
        if (stable)
        {
            start = now;
        }
        else
        {
            if (!held && !wasArmed)
                press();
            held = false;
            wasArmed = false;
        }
    }
    if (stable && !held && now - start >= 1500)
    {
        held = true;
        restart();
    }
}
void setup()
{
    initStatusLED();

    Serial.begin(115200);
    pinMode(BUTTON_PIN, INPUT_PULLUP);
    Wire.begin(SDA_PIN, SCL_PIN, 100000);
    Wire.setTimeOut(50);
    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    esp_wifi_set_channel(1, WIFI_SECOND_CHAN_NONE);
    if (esp_now_init() == ESP_OK)
    {
        esp_now_peer_info_t p = {};
        memcpy(p.peer_addr, peer, 6);
        p.channel = 1;
        p.ifidx = WIFI_IF_STA;
        p.encrypt = false;
        radioOK = esp_now_add_peer(&p) == ESP_OK;
    }
    restart();
    nextSample = micros();
    lastGood = nextSample;
    notice = "Boot complete";
}
const char *handName(Control::State s) { return s == Control::OPEN ? "OPEN" : s == Control::CLOSED ? "CLOSED"
                                                                                                   : "UNKNOWN"; }
const char *directionName(char c)
{
    switch (c)
    {
    case 'w':
        return "FORWARD";
    case 's':
        return "BACKWARD";
    case 'a':
        return "LEFT";
    case 'd':
        return "RIGHT";
    case 'q':
        return "FORWARD LEFT";
    case 'e':
        return "FORWARD RIGHT";
    case 'z':
        return "BACKWARD LEFT";
    case 'c':
        return "BACKWARD RIGHT";
    default:
        return "STOP";
    }
}
// Central state function: can also drive an LED later.
const char *systemStatus()
{
    if (!sensorsOK)
        return "SENSOR FAULT";
    if (!radioOK)
        return "RADIO FAULT";
    if (!ready)
    {
        switch (cal.phase)
        {
        case Calibration::STATIC:
            return cal.waiting ? "STATIC RETRY" : "STATIC CALIBRATION";
        case Calibration::DYNAMIC:
            return cal.waiting ? "WAITING FOR DYNAMIC" : "DYNAMIC CALIBRATION";
        case Calibration::ZERO:
            return cal.waiting ? "WAITING FOR ZERO" : "ZERO CALIBRATION";
        default:
            return "CALIBRATING";
        }
    }
    if (!ctrl.armed)
        return "READY - DISARMED";
    return command == 'x' ? "ARMED - STOPPED" : "ARMED - MOVING COMMAND";
}
void reportStatus()
{
    if (!Serial || pending != 0)
        return;
    const char *state = systemStatus();
    char key[128];
    snprintf(key, sizeof(key), "%s/%s/%s/%c/%s", state, handName(ctrl.confirmed), fault, command, notice);
    uint32_t now = millis();
    bool changed = strcmp(key, previousStatus) != 0;
    if (!changed && (rawTelemetry || now - lastStatus < 500))
        return;
    int n;
    if (!ready)
    {
        const char *instruction = cal.waiting ? cal.status : cal.phase == Calibration::DYNAMIC ? "Rotate rigid open hand around multiple axes"
                                                                                               : "Keep open hand still";
        n = snprintf(telemetry, sizeof(telemetry), "# STATUS: %s | %d/%d samples | %s | Fault: %s | %s\n", state, cal.n, cal.phase == Calibration::DYNAMIC ? 500 : 150, instruction, fault, notice);
    }
    else
    {
        n = snprintf(telemetry, sizeof(telemetry), "# STATUS: %s | Hand: %s (current %s) | Cmd: %c %s | Index: %.1f deg | Middle: %.1f deg | Roll: %.1f | Pitch: %.1f | Radio: %s | %s\n", state, handName(ctrl.confirmed), handName(ctrl.candidate), command, directionName(command), fusion.angles[1], fusion.angles[2], fusion.tilt.x, fusion.tilt.y, radioOK ? "INITIALISED" : "FAILED", notice);
    }
    if (n > 0 && n < int(sizeof(telemetry)))
    {
        pending = n;
        offset = 0;
        lastStatus = now;
        strncpy(previousStatus, key, sizeof(previousStatus) - 1);
        previousStatus[sizeof(previousStatus) - 1] = 0;
    }
}

void loop()
{
    updateStatusLED(
        cal,
        ctrl,
        sensorsOK,
        radioOK,
        ready,
        command);
    button();
    flushTelemetry();
    while (Serial.available())
    {
        char c = Serial.read();
        if (c == 'c' || c == 'C')
            restart();
        else if (c == ' ')
        {
            stopNow();
            notice = "Serial disarmed";
        }
        else if (c == 't' || c == 'T')
        {
            rawTelemetry = !rawTelemetry;
            notice = rawTelemetry ? "Raw telemetry ON" : "Raw telemetry OFF";
            previousStatus[0] = 0;
        }
        else if (c == 'n' || c == 'N')
        {
            if (!ready)
                cal.advance();
        } /* no serial arming */
    }
    uint32_t now = micros();
    if (ready && now - lastGood > TIMEOUT)
    {
        stopNow();
        ready = false;
        ctrl.reset();
        cal.restart();
        fault = "DATA_TIMEOUT";
        notice = "Recalibrate";
    }
    if (now - lastTx >= 50000)
        sendCommand(command);
    if (int32_t(now - nextSample) < 0)
    {
        reportStatus();
        return;
    }
    uint32_t late = now - nextSample;
    nextSample += PERIOD;
    if (late >= PERIOD)
        nextSample = now + PERIOD;
    if (late > PERIOD && ready)
    {
        stopNow();
        ready = false;
        ctrl.reset();
        cal.restart();
        fault = "TIMING_FAULT";
        notice = "Recalibrate";
    }
    if (!sensorsOK)
    {
        reportStatus();
        return;
    }
    Sample s;
    if (!readSample(s))
    {
        stopNow();
        ready = false;
        ctrl.reset();
        cal.restart();
        sensorsOK = false;
        fault = imuFault;
        notice = "Press button to recover";
        reportStatus();
        return;
    }
    lastGood = micros();
    uint32_t t = micros();
    if (!ready)
    {
        cal.update(s);
        if (cal.phase == Calibration::READY)
        {
            fusion.reset(cal);
            ctrl.reset();
            ready = true;
            fault = "NONE";
            notice = "Open hand and tap to arm";
        }
    }
    else
    {
        fusion.update(s);
        ctrl.observe(fusion);
    }
    char newCmd = ready && radioOK ? ctrl.command(fusion) : 'x';
    if (newCmd != command)
    {
        command = newCmd;
        sendCommand(command);
    }
    uint32_t elapsed = micros() - t;
    // Optional diagnostic output; no host is required. Suppress when USB is not connected.
    reportStatus();
    if (rawTelemetry && Serial && pending == 0)
    {
        char *line = telemetry;
        int n = snprintf(line, sizeof(telemetry), "T,%lu,%lu,%d,%d,%c,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%lu", (unsigned long)seq, (unsigned long)lastGood, int(cal.phase), int(ctrl.armed), command, fusion.angles[0], fusion.angles[1], fusion.angles[2], fusion.tilt.x, fusion.tilt.y, fusion.tilt.z, (unsigned long)elapsed);
        for (int i = 0; i < 4; i++)
        {
            V a = s.a[i], g = s.g[i];
            n += snprintf(line + n, sizeof(telemetry) - n, ",%.5f,%.5f,%.5f,%.4f,%.4f,%.4f", a.x, a.y, a.z, g.x, g.y, g.z);
        }
        if (n > 0 && n < int(sizeof(telemetry) - 1))
        {
            line[n++] = '\n';
            pending = n;
            offset = 0;
        }
    }
    seq++;
}
