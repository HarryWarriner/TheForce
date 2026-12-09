#pragma once
#include "SensorFusion.h"
struct Control
{
    enum State
    {
        UNKNOWN,
        OPEN,
        CLOSED
    };
    State candidate = UNKNOWN, confirmed = UNKNOWN;
    int streak = 0, forward = 0, right = 0;
    bool armed = false;
    void reset()
    {
        *this = Control{};
    }
    void observe(const Fusion &f)
    {
        State s =
            std::max(f.angles[1], f.angles[2]) <= 35
                ? OPEN
            : std::min(f.angles[1], f.angles[2]) > 80
                ? CLOSED
                : UNKNOWN;
        if (s == candidate)
        {
            if (streak < 5)
                streak++;
        }
        else
        {
            candidate = s;
            streak = 1;
        }
        if (streak >= 5)
            confirmed = s;
    }
    bool arm()
    {
        armed = confirmed == OPEN && candidate == OPEN && streak >= 5;
        return armed;
    }
    static int direction(double a, int prev)
    {
        if (a >= 20)
            return 1;
        if (a <= -20)
            return -1;
        if (prev == 1 && a > 12)
            return 1;
        if (prev == -1 && a < -12)
            return -1;
        return 0;
    }
    char command(const Fusion &f)
    {
        if (!armed || candidate != CLOSED || confirmed != CLOSED || std::abs(f.tilt.x) > 150 || std::abs(f.tilt.y) > 75)
        {
            forward = right = 0;
            return 'x';
        }
        forward = direction(-f.tilt.y, forward);
        right = direction(-f.tilt.x, right);

        const char map[3][3] = {
            {'z', 's', 'c'},
            {'a', 'x', 'd'},
            {'q', 'w', 'e'}};
        return map[forward + 1][right + 1];
    }
};
