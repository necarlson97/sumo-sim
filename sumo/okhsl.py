"""Okhsl (Björn Ottosson's OK HSL), as Godot's Color.ok_hsl_h / _s / _l and Color.from_ok_hsl compute it
(thirdparty/misc/ok_color.h), for the Python twins of viewer colour rules (sumo/gyoji.py robe_shades).
Colours are sRGB-encoded floats 0..1, as Color's r, g, b; h, s, l are 0..1 (h in turns)."""
from __future__ import annotations

import math

_FLT_MAX = 3.4e38


def _to_linear(x: float) -> float:
    return ((x + 0.055) / 1.055) ** 2.4 if x >= 0.04045 else x / 12.92


def _to_srgb(x: float) -> float:
    return 1.055 * x ** (1 / 2.4) - 0.055 if x >= 0.0031308 else 12.92 * x


def _cbrt(x: float) -> float:
    return math.copysign(abs(x) ** (1 / 3), x)


def linear_srgb_to_oklab(r: float, g: float, b: float) -> tuple[float, float, float]:
    l = _cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = _cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = _cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def oklab_to_linear_srgb(L: float, a: float, b: float) -> tuple[float, float, float]:
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def _max_saturation(a: float, b: float) -> float:
    if -1.88170328 * a - 0.80936493 * b > 1:
        k0, k1, k2, k3, k4 = 1.19086277, 1.76576728, 0.59662641, 0.75515197, 0.56771245
        wl, wm, ws = 4.0767416621, -3.3077115913, 0.2309699292
    elif 1.81444104 * a - 1.19445276 * b > 1:
        k0, k1, k2, k3, k4 = 0.73956515, -0.45954404, 0.08285427, 0.12541070, 0.14503204
        wl, wm, ws = -1.2684380046, 2.6097574011, -0.3413193965
    else:
        k0, k1, k2, k3, k4 = 1.35733652, -0.00915799, -1.15130210, -0.50559606, 0.00692167
        wl, wm, ws = -0.0041960863, -0.7034186147, 1.7076147010
    S = k0 + k1 * a + k2 * b + k3 * a * a + k4 * a * b
    kl = 0.3963377774 * a + 0.2158037573 * b
    km = -0.1055613458 * a - 0.0638541728 * b
    ks = -0.0894841775 * a - 1.2914855480 * b
    l_, m_, s_ = 1 + S * kl, 1 + S * km, 1 + S * ks
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    ldS, mdS, sdS = 3 * kl * l_ * l_, 3 * km * m_ * m_, 3 * ks * s_ * s_
    ldS2, mdS2, sdS2 = 6 * kl * kl * l_, 6 * km * km * m_, 6 * ks * ks * s_
    f = wl * l + wm * m + ws * s
    f1 = wl * ldS + wm * mdS + ws * sdS
    f2 = wl * ldS2 + wm * mdS2 + ws * sdS2
    return S - f * f1 / (f1 * f1 - 0.5 * f * f2)


def _cusp(a: float, b: float) -> tuple[float, float]:
    S = _max_saturation(a, b)
    rgb = oklab_to_linear_srgb(1, S * a, S * b)
    L = _cbrt(1 / max(rgb))
    return L, L * S


def _gamut_intersection(a, b, L1, C1, L0, cusp) -> float:
    Lc, Cc = cusp
    if (L1 - L0) * Cc - (Lc - L0) * C1 <= 0:
        return Cc * L0 / (C1 * Lc + Cc * (L0 - L1))
    t = Cc * (L0 - 1) / (C1 * (Lc - 1) + Cc * (L0 - L1))
    dL, dC = L1 - L0, C1
    kl = 0.3963377774 * a + 0.2158037573 * b
    km = -0.1055613458 * a - 0.0638541728 * b
    ks = -0.0894841775 * a - 1.2914855480 * b
    ldt, mdt, sdt = dL + dC * kl, dL + dC * km, dL + dC * ks
    L, C = L0 * (1 - t) + t * L1, t * C1
    l_, m_, s_ = L + C * kl, L + C * km, L + C * ks
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    l1, m1, s1 = 3 * ldt * l_ * l_, 3 * mdt * m_ * m_, 3 * sdt * s_ * s_
    l2, m2, s2 = 6 * ldt * ldt * l_, 6 * mdt * mdt * m_, 6 * sdt * sdt * s_
    best = _FLT_MAX
    for w in ((4.0767416621, -3.3077115913, 0.2309699292), (-1.2684380046, 2.6097574011, -0.3413193965),
              (-0.0041960863, -0.7034186147, 1.7076147010)):
        f = w[0] * l + w[1] * m + w[2] * s - 1
        f1 = w[0] * l1 + w[1] * m1 + w[2] * s1
        f2 = w[0] * l2 + w[1] * m2 + w[2] * s2
        u = f1 / (f1 * f1 - 0.5 * f * f2)
        best = min(best, -f * u if u >= 0 else _FLT_MAX)
    return t + best


_K1, _K2 = 0.206, 0.03
_K3 = (1 + _K1) / (1 + _K2)


def _toe(x: float) -> float:
    return 0.5 * (_K3 * x - _K1 + math.sqrt((_K3 * x - _K1) ** 2 + 4 * _K2 * _K3 * x))


def _toe_inv(x: float) -> float:
    return (x * x + _K1 * x) / (_K3 * (x + _K2))


def _st_mid(a: float, b: float) -> tuple[float, float]:
    S = 0.11516993 + 1 / (7.44778970 + 4.15901240 * b + a * (-2.19557347 + 1.75198401 * b + a * (
        -2.13704948 - 10.02301043 * b + a * (-4.24894561 + 5.38770819 * b + 4.69891013 * a))))
    T = 0.11239642 + 1 / (1.61320320 - 0.68124379 * b + a * (0.40370612 + 0.90148123 * b + a * (
        -0.27087943 + 0.61223990 * b + a * (0.00299215 - 0.45399568 * b - 0.14661872 * a))))
    return S, T


def _cs(L: float, a: float, b: float) -> tuple[float, float, float]:
    cusp = _cusp(a, b)
    C_max = _gamut_intersection(a, b, L, 1, L, cusp)
    S_max, T_max = cusp[1] / cusp[0], cusp[1] / (1 - cusp[0])
    k = C_max / min(L * S_max, (1 - L) * T_max)
    S_mid, T_mid = _st_mid(a, b)
    Ca, Cb = L * S_mid, (1 - L) * T_mid
    C_mid = 0.9 * k * math.sqrt(math.sqrt(1 / (1 / Ca ** 4 + 1 / Cb ** 4)))
    Ca, Cb = L * 0.4, (1 - L) * 0.8
    C_0 = math.sqrt(1 / (1 / Ca ** 2 + 1 / Cb ** 2))
    return C_0, C_mid, C_max


def to_okhsl(rgb) -> tuple[float, float, float]:
    """(h, s, l) of an sRGB colour (Color.ok_hsl_h / _s / _l)."""
    L, a, b = linear_srgb_to_oklab(*(_to_linear(float(c)) for c in rgb[:3]))
    C = math.hypot(a, b)
    if C < 1e-9:
        return 0.0, 0.0, _toe(L)
    a_, b_ = a / C, b / C
    h = 0.5 + 0.5 * math.atan2(-b, -a) / math.pi
    C_0, C_mid, C_max = _cs(L, a_, b_)
    mid, mid_inv = 0.8, 1.25
    if C < C_mid:
        k1 = mid * C_0
        k2 = 1 - k1 / C_mid
        s = C / (k1 + k2 * C) * mid
    else:
        k0, k1 = C_mid, (1 - mid) * C_mid * C_mid * mid_inv * mid_inv / C_0
        k2 = 1 - k1 / (C_max - C_mid)
        s = mid + (1 - mid) * (C - k0) / (k1 + k2 * (C - k0))
    return h, s, _toe(L)


def from_okhsl(h: float, s: float, l: float) -> tuple[float, float, float]:
    """The sRGB colour (Color.from_ok_hsl), each channel clamped to 0..1."""
    if l >= 1:
        return 1.0, 1.0, 1.0
    if l <= 0:
        return 0.0, 0.0, 0.0
    a_, b_ = math.cos(2 * math.pi * h), math.sin(2 * math.pi * h)
    L = _toe_inv(l)
    C_0, C_mid, C_max = _cs(L, a_, b_)
    mid, mid_inv = 0.8, 1.25
    if s < mid:
        t = mid_inv * s
        k1 = mid * C_0
        k2 = 1 - k1 / C_mid
        C = t * k1 / (1 - k2 * t)
    else:
        t = (s - mid) / (1 - mid)
        k0, k1 = C_mid, (1 - mid) * C_mid * C_mid * mid_inv * mid_inv / C_0
        k2 = 1 - k1 / (C_max - C_mid)
        C = k0 + t * k1 / (1 - k2 * t)
    rgb = oklab_to_linear_srgb(L, C * a_, C * b_)
    return tuple(min(max(_to_srgb(max(c, 0.0)), 0.0), 1.0) for c in rgb)
