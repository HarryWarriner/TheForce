#pragma once
#include "RotationMath.h"
struct Sample
{
    V a[4], g[4];
};
struct Calibration
{
    enum Phase
    {
        STATIC,
        DYNAMIC,
        ZERO,
        READY
    };
    Phase phase = STATIC;
    V bias[4];
    Q mount[3], initial;
    int n = 0;
    Sample samples[500];
    const char *status = "Open hand, stay still";
    bool waiting = false;
    void restart()
    {
        phase = STATIC;
        n = 0;
        waiting = false;
        status = "Open hand, stay still";
    }
    void advance()
    {
        if (waiting)
        {
            waiting = false;
            n = 0;
        }
    }
    void update(const Sample &s)
    {
        if (waiting || phase == READY)
            return;
        samples[n++] = s;
        int needed = phase == DYNAMIC ? 500 : 150;
        if (n < needed)
            return;
        n = 0;
        if (phase != DYNAMIC)
        {
            V a[4], g[4];
            for (int j = 0; j < needed; j++)
                for (int i = 0; i < 4; i++)
                {
                    a[i] = a[i] + samples[j].a[i];
                    g[i] = g[i] + samples[j].g[i];
                }
            for (int i = 0; i < 4; i++)
            {
                a[i] = a[i] * (1. / needed);
                g[i] = g[i] * (1. / needed);
                for (int k = 0; k < 3; k++)
                {
                    double va = 0, vg = 0;
                    for (int j = 0; j < needed; j++)
                    {
                        double da = samples[j].a[i].at(k) - a[i].at(k), dg = samples[j].g[i].at(k) - g[i].at(k);
                        va += da * da;
                        vg += dg * dg;
                    }
                    if (va / needed > .05 * .05 || vg / needed > 4 || g[i].norm() > 20 || a[i].norm() < .85 || a[i].norm() > 1.15)
                    {
                        status = "Static rejected; stay still, press button to retry";
                        waiting = true;
                        return;
                    }
                }
            }
            for (int i = 0; i < 4; i++)
                bias[i] = g[i];
            if (phase == STATIC)
            {
                phase = DYNAMIC;
                waiting = true;
                status = "Keep fingers straight; press button then rotate around multiple axes for 10 s";
            }
            else
            {
                initial = gravityAlign(a[3]);
                phase = READY;
                status = "Calibrated; open hand and press button to arm";
            }
            return;
        }
        double cov[3][3][3] = {}, gram[3][3] = {}, power = 0;
        int count = 0;
        for (int j = 0; j < needed; j++)
        {
            V h = samples[j].g[3] - bias[3];
            if (h.norm() <= 15)
                continue;
            count++;
            power += h.dot(h);
            for (int p = 0; p < 3; p++)
                for (int q = 0; q < 3; q++)
                {
                    gram[p][q] += h.at(p) * h.at(q);
                    for (int i = 0; i < 3; i++)
                        cov[i][p][q] += (samples[j].g[i] - bias[i]).at(p) * h.at(q);
                }
        }
        double u[3][3];
        eigen(gram, u);
        double d[3] = {gram[0][0], gram[1][1], gram[2][2]};
        std::sort(d, d + 3);
        if (count < 80 || d[1] < .04 * d[2])
        {
            waiting = true;
            status = "Insufficient multi-axis motion; press to retry";
            return;
        }
        for (int i = 0; i < 3; i++)
        {
            mount[i] = fitRotation(cov[i]);
            double err = 0;
            for (int j = 0; j < needed; j++)
            {
                V h = samples[j].g[3] - bias[3];
                if (h.norm() <= 15)
                    continue;
                V e = mount[i].apply(samples[j].g[i] - bias[i]) - h;
                err += e.dot(e);
            }
            if (i > 0 && std::sqrt(err / power) > .30)
            {
                waiting = true;
                status = "Poor finger alignment; keep fingers rigid, press to retry";
                return;
            }
        }
        phase = ZERO;
        waiting = true;
        status = "Return to open hand; press button then stay still 3 s";
    }
};
