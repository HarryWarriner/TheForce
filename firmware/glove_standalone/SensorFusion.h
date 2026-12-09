#pragma once
#include "Calibration.h"
struct Fusion
{
    Q hand, initial, relative[3], mount[3];
    V bias[4], tilt;
    double angles[3] = {};
    void reset(const Calibration &c)
    {
        hand = initial = c.initial;
        tilt = {};
        for (int i = 0; i < 4; i++)
            bias[i] = c.bias[i];
        for (int i = 0; i < 3; i++)
        {
            relative[i] = Q{};
            mount[i] = c.mount[i];
            angles[i] = 0;
        }
    }
    static bool gate(V a) { return a.norm() > .85 && a.norm() < 1.15; }
    void update(const Sample &s)
    {
        V w[4];
        for (int i = 0; i < 4; i++)
            w[i] = (s.g[i] - bias[i]) * RAD;
        V wh = w[3];
        Q dh = Q::exp(wh * .02);
        for (int i = 0; i < 3; i++)
        {
            Q q = (dh.inv() * relative[i] * Q::exp(mount[i].apply(w[i]) * .02)).unit();
            if (gate(s.a[3]) && gate(s.a[i]))
            {
                V measured = mount[i].apply(s.a[i].unit()), predicted = q.inv().apply(s.a[3].unit());
                q = (q * Q::exp(measured.cross(predicted) * (.02 * 1.5))).unit();
            }
            relative[i] = q;
            angles[i] = q.angle();
        }
        if (gate(s.a[3]))
            wh = wh + s.a[3].unit().cross(hand.inv().apply({0, 0, 1})) * 1.5;
        hand = (hand * Q::exp(wh * .02)).unit();
        tilt = (initial.inv() * hand).unit().euler();
    }
};
