#pragma once
#include <Arduino.h>
#include <cstring>
#include "ControlLogic.h"
constexpr int LED_R = 7, LED_G = 8, LED_B = 9;
constexpr bool LED_COMMON_ANODE = true;
inline void setStatusLED(bool r, bool g, bool b)
{
    digitalWrite(LED_R, r ^ LED_COMMON_ANODE ? HIGH : LOW);
    digitalWrite(LED_G, g ^ LED_COMMON_ANODE ? HIGH : LOW);
    digitalWrite(LED_B, b ^ LED_COMMON_ANODE ? HIGH : LOW);
}
inline void initStatusLED()
{
    pinMode(LED_R, OUTPUT);
    pinMode(LED_G, OUTPUT);
    pinMode(LED_B, OUTPUT);
    setStatusLED(false, false, false);
}
inline void updateStatusLED(const Calibration &cal, const Control &ctrl, bool sensorsOK, bool radioOK, bool ready, char command)
{
    bool blink = (millis() / 250) % 2 == 0;
    if (!sensorsOK || !radioOK)
    {
        setStatusLED(blink, false, false);
        return;
    }
    if (!ready)
    {
        if (cal.waiting && (cal.phase == Calibration::STATIC || std::strncmp(cal.status, "Insufficient", 12) == 0 || std::strncmp(cal.status, "Poor", 4) == 0 || std::strncmp(cal.status, "Static rejected", 15) == 0))
        {
            setStatusLED(blink, false, false);
            return;
        }
        switch (cal.phase)
        {
        case Calibration::STATIC:
            setStatusLED(blink, blink, false);
            break;
        case Calibration::DYNAMIC:
        {
            bool on = cal.waiting || blink;
            setStatusLED(cal.waiting, cal.waiting, on && !cal.waiting);
            break;
        }
        case Calibration::ZERO:
            if (cal.waiting)
                setStatusLED(false, false, true);
            else
                setStatusLED(blink, false, blink);
            break;
        default:
            setStatusLED(false, false, false);
            break;
        }
        return;
    }
    if (!ctrl.armed)
    {
        setStatusLED(false, blink, false);
        return;
    }
    setStatusLED(false, true, command != 'x');
}
