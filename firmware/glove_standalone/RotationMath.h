#pragma once
#include <cmath>
#include <algorithm>
struct V
{
    double x = 0, y = 0, z = 0;
    V operator+(V b) const { return {x + b.x, y + b.y, z + b.z}; }
    V operator-(V b) const { return {x - b.x, y - b.y, z - b.z}; }
    V operator*(double s) const { return {x * s, y * s, z * s}; }
    double dot(V b) const { return x * b.x + y * b.y + z * b.z; }
    double norm() const { return std::sqrt(dot(*this)); }
    V unit() const { return *this * (1 / std::max(norm(), 1e-12)); }
    V cross(V b) const { return {y * b.z - z * b.y, z * b.x - x * b.z, x * b.y - y * b.x}; }
    double at(int i) const { return i == 0 ? x : i == 1 ? y
                                                        : z; }
};
constexpr double RAD = 0.017453292519943295;
inline double clamp1(double x) { return std::max(-1., std::min(1., x)); }
struct Q
{
    double w = 1, x = 0, y = 0, z = 0;
    Q inv() const { return {w, -x, -y, -z}; }
    Q operator*(Q b) const { return {w * b.w - x * b.x - y * b.y - z * b.z, w * b.x + x * b.w + y * b.z - z * b.y, w * b.y - x * b.z + y * b.w + z * b.x, w * b.z + x * b.y - y * b.x + z * b.w}; }
    Q unit() const
    {
        double n = std::sqrt(w * w + x * x + y * y + z * z);
        return {w / n, x / n, y / n, z / n};
    }
    V apply(V v) const
    {
        Q p = (*this) * Q{0, v.x, v.y, v.z} * inv();
        return {p.x, p.y, p.z};
    }
    static Q exp(V v)
    {
        double a = v.norm(), s = a < 1e-10 ? .5 : std::sin(a / 2) / a;
        return {std::cos(a / 2), v.x * s, v.y * s, v.z * s};
    }
    double angle() const { return 2 * std::atan2(std::sqrt(x * x + y * y + z * z), std::abs(w)) / RAD; }
    V euler() const { return {std::atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)) / RAD, std::asin(clamp1(2 * (w * y - z * x))) / RAD, std::atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)) / RAD}; }
};
inline Q gravityAlign(V a)
{
    a = a.unit();
    V b{0, 0, 1};
    V c = a.cross(b);
    if (a.dot(b) < -0.999999999)
        return {0, 1, 0, 0};
    return Q{1 + a.dot(b), c.x, c.y, c.z}.unit();
}
// Jacobi eigensolver for symmetric matrices; columns of U are eigenvectors.
template <int N>
void eigen(double (&a)[N][N], double (&u)[N][N])
{
    for (int i = 0; i < N; i++)
        for (int j = 0; j < N; j++)
            u[i][j] = (i == j);
    for (int k = 0; k < 100; k++)
    {
        int p = 0, q = 1;
        double m = 0;
        for (int i = 0; i < N; i++)
            for (int j = i + 1; j < N; j++)
                if (std::abs(a[i][j]) > m)
                {
                    m = std::abs(a[i][j]);
                    p = i;
                    q = j;
                }
        if (m < 1e-10)
            break;
        double t = .5 * std::atan2(2 * a[p][q], a[q][q] - a[p][p]), c = std::cos(t), s = std::sin(t), pp = a[p][p], qq = a[q][q], pq = a[p][q];
        for (int i = 0; i < N; i++)
            if (i != p && i != q)
            {
                double ip = a[i][p], iq = a[i][q];
                a[i][p] = a[p][i] = c * ip - s * iq;
                a[i][q] = a[q][i] = s * ip + c * iq;
            }
        a[p][p] = c * c * pp - 2 * s * c * pq + s * s * qq;
        a[q][q] = s * s * pp + 2 * s * c * pq + c * c * qq;
        a[p][q] = a[q][p] = 0;
        for (int i = 0; i < N; i++)
        {
            double ip = u[i][p], iq = u[i][q];
            u[i][p] = c * ip - s * iq;
            u[i][q] = s * ip + c * iq;
        }
    }
}
// Horn quaternion fit, mapping source to target; covariance = source * target^T.
inline Q fitRotation(double h[3][3])
{
    double tr = h[0][0] + h[1][1] + h[2][2];
    double a[4][4] = {{tr, h[1][2] - h[2][1], h[2][0] - h[0][2], h[0][1] - h[1][0]}, {h[1][2] - h[2][1], 2 * h[0][0] - tr, h[0][1] + h[1][0], h[0][2] + h[2][0]}, {h[2][0] - h[0][2], h[0][1] + h[1][0], 2 * h[1][1] - tr, h[1][2] + h[2][1]}, {h[0][1] - h[1][0], h[0][2] + h[2][0], h[1][2] + h[2][1], 2 * h[2][2] - tr}};
    double u[4][4];
    eigen(a, u);
    int k = 0;
    for (int i = 1; i < 4; i++)
        if (a[i][i] > a[k][k])
            k = i;
    return Q{u[0][k], u[1][k], u[2][k], u[3][k]}.unit();
}
