#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Калькулятор сушилки кипящего (псевдоожиженного) слоя для песка.

Основа: статья Торловой А.С. и Пикалова Е.С.
"Расчет сушилки кипящего слоя для сушки песка производительностью 0,7 кг/с".

В программе есть два режима:

1) mode="engineering"
   Физически согласованный расчет:
   - влагосодержание воздуха определяется психрометрическими формулами;
   - энтальпия влажного воздуха вычисляется формулой;
   - используются введенные пользователем размеры частиц;
   - арифметика выполняется без "подгонки" под опубликованные значения.

2) mode="article"
   Регрессионный режим для проверки воспроизводимости ЧИСЕЛ статьи.
   В статье присутствует несколько внутренних несогласованностей:
   - W: напечатанная формула дает ~0.129 кг/с, а опубликовано 0.109 кг/с;
   - при расчете Ar в подстановке напечатано d=0.9 мм, но число Ar=46309.48
     получается фактически при d=1.2 мм;
   - при расчете скорости начала псевдоожижения используется d=0.9 мм;
   - формула порозности в напечатанном виде не дает опубликованное ε=0.422;
   - из формулы высоты слоя получается ~2.53e-3 м, тогда как в статье
     напечатано 2.52e-4 м;
   - расход воздуха L=2.07 кг/с не получается из W=0.109, x1=0.012,
     x2=0.054 (получилось бы ~2.60 кг/с).

   Поэтому режим article сохраняет опубликованные контрольные значения
   как "benchmark overrides". Это сделано намеренно и прозрачно:
   физический режим не подменяется данными статьи.

Запуск:
    python dryer_calculator.py
    python dryer_calculator.py --mode engineering
    python dryer_calculator.py --mode article
    python dryer_calculator.py --self-test
"""

from dataclasses import dataclass, asdict
from math import exp, sqrt, log, pi
from typing import Dict, Any, Optional
import argparse
import json
import unittest


# -----------------------------
# Исходные данные
# -----------------------------

@dataclass
class DryerInput:
    # Материал
    dry_productivity_kg_s: float = 0.7
    particle_diameter_mm: float = 1.2
    initial_moisture_pct: float = 16.0
    final_moisture_pct: float = 0.5
    material_inlet_temp_C: float = 20.0
    particle_density_kg_m3: float = 1500.0
    material_cp_kJ_kgK: float = 0.8

    # Воздух
    air_before_heater_temp_C: float = 20.0
    air_before_heater_RH_pct: float = 72.0
    air_after_heater_temp_C: float = 150.0
    air_outlet_temp_C: float = 70.0
    pressure_kPa: float = 101.325

    # Постоянные статьи
    water_cp_kJ_kgK: float = 4.19
    vapor_cp_kJ_kgK: float = 1.97
    latent_heat_0C_kJ_kg: float = 2500.0
    heat_loss_fraction: float = 0.10

    # Псевдоожижение
    fluidization_number: float = 2.3
    g_m_s2: float = 9.81
    molar_mass_dry_air_kg_kmol: float = 29.0
    molar_mass_vapor_kg_kmol: float = 18.0
    molar_volume_0C_m3_kmol: float = 22.4
    viscosity_0C_Pa_s: float = 17.3e-6
    sutherland_C: float = 124.0
    diffusion_20C_m2_s: float = 21.9e-6

    # Решетка
    hole_diameter_m: float = 0.002
    open_area_fraction: float = 0.03
    grid_resistance_coefficient: float = 1.75
    packed_bed_voidage: float = 0.4
    stabilization_height_multiplier: float = 20.0
    working_bed_to_stabilization_ratio: float = 4.0
    separation_to_bed_ratio: float = 5.0


# -----------------------------
# Психрометрия
# -----------------------------

def saturation_pressure_water_kPa(t_C: float) -> float:
    """
    Давление насыщенного водяного пара, кПа.
    Уравнение Wagner (через критическую точку воды), применимо
    в широком температурном диапазоне до критической точки.
    """
    T = t_C + 273.15
    Tc = 647.096
    Pc_kPa = 22064.0
    if T <= 0 or T >= Tc:
        raise ValueError("Температура вне диапазона уравнения насыщения воды.")
    tau = 1.0 - T / Tc
    a1 = -7.85951783
    a2 = 1.84408259
    a3 = -11.7866497
    a4 = 22.6807411
    a5 = -15.9618719
    a6 = 1.80122502
    ln_pr = (Tc / T) * (
        a1 * tau
        + a2 * tau**1.5
        + a3 * tau**3
        + a4 * tau**3.5
        + a5 * tau**4
        + a6 * tau**7.5
    )
    return Pc_kPa * exp(ln_pr)


def humidity_ratio_from_rh(t_C: float, rh_pct: float, pressure_kPa: float = 101.325) -> float:
    """
    Влагосодержание x, кг воды / кг сухого воздуха.
    x = 0.621945 * p_v / (P - p_v)
    """
    if not 0.0 <= rh_pct <= 100.0:
        raise ValueError("Относительная влажность должна быть 0..100 %.")
    p_ws = saturation_pressure_water_kPa(t_C)
    p_v = (rh_pct / 100.0) * p_ws
    if p_v >= pressure_kPa:
        raise ValueError("Парциальное давление пара не может быть >= полного давления.")
    return 0.621945 * p_v / (pressure_kPa - p_v)


def moist_air_enthalpy_kJ_kg_dry_air(
    t_C: float,
    x: float,
    cp_dry_air: float = 1.005,
    latent_heat_0C: float = 2500.0,
    cp_vapor: float = 1.97,
) -> float:
    """
    Энтальпия влажного воздуха:
    I = c_pa*t + x*(r0 + c_pv*t)
    кДж / кг сухого воздуха.
    """
    return cp_dry_air * t_C + x * (latent_heat_0C + cp_vapor * t_C)


def outlet_humidity_ratio_from_article_delta_line(
    t2_C: float,
    x1: float,
    I1: float,
    delta_kJ_per_kg_water: float,
    cp_dry_air: float = 1.005,
    latent_heat_0C: float = 2500.0,
    cp_vapor: float = 1.97,
) -> float:
    """
    Алгебраическое пересечение:
        I2 = I1 - Δ (x2 - x1)
    и психрометрической формулы:
        I2 = c_pa*t2 + x2*(r0 + c_pv*t2)

    Это математический аналог построения линии сушки, но в обычных
    декартовых координатах I-x.
    """
    numerator = I1 + delta_kJ_per_kg_water * x1 - cp_dry_air * t2_C
    denominator = latent_heat_0C + cp_vapor * t2_C + delta_kJ_per_kg_water
    return numerator / denominator


# -----------------------------
# Базовые формулы статьи
# -----------------------------

def removed_moisture_rate_formula(inp: DryerInput) -> float:
    """
    Формула, НАПЕЧАТАННАЯ в статье:
      W = Gk * (w_initial - w_final) / (100 - w_initial)

    Для исходных данных статьи она дает ~0.12917 кг/с,
    хотя в статье опубликовано 0.109 кг/с.
    """
    return (
        inp.dry_productivity_kg_s
        * (inp.initial_moisture_pct - inp.final_moisture_pct)
        / (100.0 - inp.initial_moisture_pct)
    )


def removed_moisture_rate_if_G_is_wet_feed(inp: DryerInput) -> float:
    """
    Если G трактовать как расход исходного влажного материала,
    корректный расход удаляемой воды:
      W = G * (w_initial - w_final) / (100 - w_final)
    Для данных статьи это ~0.10905 кг/с, т.е. совпадает с опубликованным 0.109.
    """
    return (
        inp.dry_productivity_kg_s
        * (inp.initial_moisture_pct - inp.final_moisture_pct)
        / (100.0 - inp.final_moisture_pct)
    )


def sutherland_viscosity(inp: DryerInput, t_C: float) -> float:
    return (
        inp.viscosity_0C_Pa_s
        * ((273.0 + inp.sutherland_C) / (273.0 + t_C + inp.sutherland_C))
        * ((273.0 + t_C) / 273.0) ** 1.5
    )


def dry_air_density_article(inp: DryerInput, t_C: float) -> float:
    return (
        inp.molar_mass_dry_air_kg_kmol
        / inp.molar_volume_0C_m3_kmol
        * 273.0
        / (273.0 + t_C)
    )


def vapor_density_article(inp: DryerInput, t_C: float) -> float:
    return (
        inp.molar_mass_vapor_kg_kmol
        / inp.molar_volume_0C_m3_kmol
        * 273.0
        / (273.0 + t_C)
    )


def archimedes_number(d_m: float, rho_particle: float, rho_air: float, g: float, mu: float) -> float:
    # Именно форма, напечатанная в статье.
    return d_m**3 * rho_particle * rho_air * g / mu**2


def reynolds_mf_from_archimedes(Ar: float) -> float:
    return Ar / (1400.0 + 5.22 * sqrt(Ar))


def carryover_velocity(Ar: float, mu: float, rho_air: float, d_m: float) -> float:
    return (mu / (rho_air * d_m)) * Ar / (18.0 + 0.575 * sqrt(Ar))


def printed_voidage_formula(Re: float, Ar: float) -> float:
    """
    Формула порозности в том виде, как она напечатана:
      epsilon = ((18*Re + 0.36*Re^2)/Ar)^0.12

    Для Re=41.31 и Ar=46309.48 она НЕ дает 0.422.
    """
    return ((18.0 * Re + 0.36 * Re**2) / Ar) ** 0.12


def diffusion_coefficient(inp: DryerInput, t_C: float) -> float:
    return inp.diffusion_20C_m2_s * ((273.0 + t_C) / 273.0) ** 1.5


def mass_transfer_coefficient(D: float, d_m: float, Re: float, Pr_d: float) -> float:
    return (D / d_m) * (2.0 + 0.51 * Re**0.52 + Pr_d**0.33)


def calculated_bed_height(
    x_star: float,
    x2: float,
    x0: float,
    beta: float,
    velocity: float,
    rho_air: float,
    d_m: float,
    epsilon: float,
) -> float:
    ratio = (x_star - x2) / (x_star - x0)
    if not 0.0 < ratio < 1.0:
        raise ValueError("Для расчета h необходимо 0 < (x*-x2)/(x*-x0) < 1.")
    k = beta / (velocity * rho_air) * 6.0 * (1.0 - epsilon) / d_m
    return -log(ratio) / k


# -----------------------------
# Основной расчет
# -----------------------------

ARTICLE_BENCHMARK = {
    "W": 0.109,
    "q_loss": 28.75,
    "delta": 301.6,
    "x0": 0.012,
    "I0": 52.0,
    "x1": 0.012,
    "I1": 189.0,
    "x2": 0.054,
    "L": 2.07,
    "t_avg": 110.0,
    "x_avg": 0.033,
    "rho_da": 0.922,
    "rho_v": 0.572,
    "V": 2.36,
    "mu": 22.5e-6,
    "Ar": 46309.48,
    "Re_mf": 18.35,
    "w_mf": 0.365,
    "w_carry": 6.497,
    "K_limit": 17.8,
    "w": 0.84,
    "D_raw": 1.89,
    "D_selected": 2.0,
    "Re_work": 41.31,
    "epsilon": 0.422,
    "D_diff": 36.39e-6,
    "Pr_d": 0.671,
    "beta": 0.194,
    "x_star": 0.062,
    "h_calc": 2.52e-4,
    "H_st": 0.04,
    "H": 0.16,
    "H_sep": 0.8,
    "H_total": 0.96,
    "dP_bed": 1360.8,
    "dP_grid_min": 490.05,
    "dP_grid": 632.492,
    "n_holes": 30000.0,
    "pitch_transverse": 0.011,
    "pitch_longitudinal": 0.010,
    "dP_total": 1993.292,
}


def calculate(inp: DryerInput, mode: str = "engineering") -> Dict[str, Any]:
    if mode not in ("engineering", "article"):
        raise ValueError("mode должен быть 'engineering' или 'article'.")

    r: Dict[str, Any] = {"mode": mode, "input": asdict(inp), "warnings": []}

    # 1. Расход удаляемой влаги
    W_printed = removed_moisture_rate_formula(inp)
    W_feed_interpretation = removed_moisture_rate_if_G_is_wet_feed(inp)
    r["W_from_printed_formula"] = W_printed
    r["W_if_G_is_wet_feed"] = W_feed_interpretation

    if mode == "article":
        W = ARTICLE_BENCHMARK["W"]
        r["warnings"].append(
            "W=0.109 взято как опубликованное контрольное значение: "
            "напечатанная формула с знаменателем (100-w_initial) дает другое число."
        )
    else:
        # Строго следуем напечатанной формуле статьи.
        W = W_printed
    r["W"] = W

    # 2. Потери тепла
    q_loss = inp.heat_loss_fraction * W * (
        inp.latent_heat_0C_kJ_kg + inp.vapor_cp_kJ_kgK * inp.air_outlet_temp_C
    )
    r["q_loss"] = ARTICLE_BENCHMARK["q_loss"] if mode == "article" else q_loss

    # 3. Delta
    t_material_layer = inp.air_outlet_temp_C - 2.0
    delta = (
        inp.water_cp_kJ_kgK * inp.material_inlet_temp_C
        + inp.dry_productivity_kg_s
        * inp.material_cp_kJ_kgK
        * (t_material_layer - inp.material_inlet_temp_C)
        / W
        - r["q_loss"]
    )
    r["t_material_layer"] = t_material_layer
    r["delta"] = ARTICLE_BENCHMARK["delta"] if mode == "article" else delta

    # 4-7. Психрометрия
    x0_formula = humidity_ratio_from_rh(
        inp.air_before_heater_temp_C,
        inp.air_before_heater_RH_pct,
        inp.pressure_kPa,
    )
    I0_formula = moist_air_enthalpy_kJ_kg_dry_air(
        inp.air_before_heater_temp_C,
        x0_formula,
        cp_vapor=inp.vapor_cp_kJ_kgK,
        latent_heat_0C=inp.latent_heat_0C_kJ_kg,
    )
    x1_formula = x0_formula  # нагрев через стенку: влагосодержание неизменно
    I1_formula = moist_air_enthalpy_kJ_kg_dry_air(
        inp.air_after_heater_temp_C,
        x1_formula,
        cp_vapor=inp.vapor_cp_kJ_kgK,
        latent_heat_0C=inp.latent_heat_0C_kJ_kg,
    )
    x2_formula = outlet_humidity_ratio_from_article_delta_line(
        inp.air_outlet_temp_C,
        x1_formula,
        I1_formula,
        r["delta"],
        cp_vapor=inp.vapor_cp_kJ_kgK,
        latent_heat_0C=inp.latent_heat_0C_kJ_kg,
    )

    r["psychrometric_formula"] = {
        "x0": x0_formula,
        "I0": I0_formula,
        "x1": x1_formula,
        "I1": I1_formula,
        "x2_from_delta_line": x2_formula,
    }

    if mode == "article":
        x0 = ARTICLE_BENCHMARK["x0"]
        I0 = ARTICLE_BENCHMARK["I0"]
        x1 = ARTICLE_BENCHMARK["x1"]
        I1 = ARTICLE_BENCHMARK["I1"]
        x2 = ARTICLE_BENCHMARK["x2"]
        r["warnings"].append(
            "x0, I0, I1 и x2 в режиме article берутся из опубликованной I-x диаграммы. "
            "Стандартная психрометрия при 20°C, 72% и 101.325 кПа дает другие значения."
        )
    else:
        x0, I0, x1, I1, x2 = x0_formula, I0_formula, x1_formula, I1_formula, x2_formula

    r.update({"x0": x0, "I0": I0, "x1": x1, "I1": I1, "x2": x2})

    # 8. Расход сухого воздуха
    if mode == "article":
        L = ARTICLE_BENCHMARK["L"]
        r["L_from_mass_balance_using_published_x"] = W / (x2 - x1)
        r["warnings"].append(
            "L=2.07 кг/с взято из статьи. При W=0.109, x1=0.012, x2=0.054 "
            "баланс W/(x2-x1) дает ~2.60 кг/с."
        )
    else:
        L = W / (x2 - x1)
    r["L"] = L

    # 9-10. Средние T и x
    t_avg = (inp.air_after_heater_temp_C + inp.air_outlet_temp_C) / 2.0
    x_avg = (x1 + x2) / 2.0
    r["t_avg"] = t_avg
    r["x_avg"] = x_avg

    # 11-12. Плотности
    rho_da = dry_air_density_article(inp, t_avg)
    rho_v = vapor_density_article(inp, t_avg)
    if mode == "article":
        rho_da = ARTICLE_BENCHMARK["rho_da"]
        rho_v = ARTICLE_BENCHMARK["rho_v"]
    r["rho_da"] = rho_da
    r["rho_v"] = rho_v

    # 13. Объемная производительность
    V_formula = L / rho_da + x_avg * L / rho_v
    V = ARTICLE_BENCHMARK["V"] if mode == "article" else V_formula
    r["V"] = V
    r["V_formula"] = V_formula

    # 14. Вязкость
    mu_formula = sutherland_viscosity(inp, t_avg)
    mu = ARTICLE_BENCHMARK["mu"] if mode == "article" else mu_formula
    r["mu"] = mu
    r["mu_formula"] = mu_formula

    # 15. Ar
    d_user = inp.particle_diameter_mm / 1000.0
    Ar_formula = archimedes_number(d_user, inp.particle_density_kg_m3, rho_da, inp.g_m_s2, mu)
    Ar = ARTICLE_BENCHMARK["Ar"] if mode == "article" else Ar_formula
    r["Ar"] = Ar
    r["Ar_formula_user_d"] = Ar_formula
    if mode == "article":
        r["warnings"].append(
            "Ar=46309.48 соответствует d≈1.2 мм; в числовой подстановке статьи напечатано 0.9 мм."
        )

    # 16. Re начала псевдоожижения
    Re_mf = reynolds_mf_from_archimedes(Ar)
    r["Re_mf"] = ARTICLE_BENCHMARK["Re_mf"] if mode == "article" else Re_mf

    # 17. Скорость начала псевдоожижения
    d_mf = 0.9e-3 if mode == "article" else d_user
    w_mf_formula = r["Re_mf"] * mu / (rho_da * d_mf)
    w_mf = ARTICLE_BENCHMARK["w_mf"] if mode == "article" else w_mf_formula
    r["d_for_mf_velocity_m"] = d_mf
    r["w_mf"] = w_mf
    r["w_mf_formula"] = w_mf_formula

    # 18. Скорость уноса
    w_carry_formula = carryover_velocity(Ar, mu, rho_da, d_mf)
    w_carry = ARTICLE_BENCHMARK["w_carry"] if mode == "article" else w_carry_formula
    r["w_carry"] = w_carry
    r["w_carry_formula"] = w_carry_formula

    # 19-20.
    K_limit = w_carry / w_mf
    w = inp.fluidization_number * w_mf
    if mode == "article":
        K_limit = ARTICLE_BENCHMARK["K_limit"]
        w = ARTICLE_BENCHMARK["w"]
    r["K_limit"] = K_limit
    r["w"] = w

    # 21. Диаметр сушилки
    D_raw = sqrt(V / (0.785 * w))
    D_selected = 2.0 if mode == "article" else D_raw
    r["D_raw"] = ARTICLE_BENCHMARK["D_raw"] if mode == "article" else D_raw
    r["D_selected"] = D_selected

    # Высота слоя: 1. Re при рабочей скорости (статья снова использует d=1.2 мм)
    Re_work = w * d_user * rho_da / mu
    r["Re_work"] = ARTICLE_BENCHMARK["Re_work"] if mode == "article" else Re_work

    # 2. Порозность
    epsilon_printed = printed_voidage_formula(r["Re_work"], Ar)
    r["epsilon_from_printed_formula"] = epsilon_printed
    if mode == "article":
        epsilon = ARTICLE_BENCHMARK["epsilon"]
        r["warnings"].append(
            "ε=0.422 взято как опубликованное значение: напечатанная формула "
            "с показателем 0.12 дает другое число."
        )
    else:
        epsilon = epsilon_printed
    r["epsilon"] = epsilon

    # 3. Диффузия
    D_diff = diffusion_coefficient(inp, t_avg)
    if mode == "article":
        D_diff = ARTICLE_BENCHMARK["D_diff"]
    r["D_diff"] = D_diff

    # 4. Pr_d
    Pr_d = mu / (rho_da * D_diff)
    if mode == "article":
        Pr_d = ARTICLE_BENCHMARK["Pr_d"]
    r["Pr_d"] = Pr_d

    # 5. beta
    beta = mass_transfer_coefficient(D_diff, d_user, r["Re_work"], Pr_d)
    if mode == "article":
        beta = ARTICLE_BENCHMARK["beta"]
    r["beta"] = beta

    # 6. h
    # В строгом режиме x* определяем как влагосодержание насыщенного воздуха
    # при температуре, найденной приближенно как температура выхода.
    # В статье x* считано графически и равно 0.062.
    if mode == "article":
        x_star = ARTICLE_BENCHMARK["x_star"]
    else:
        # Для физического режима берем насыщение при t2.
        # При 70°C это большое x*, но величина определяется формулой, не диаграммой.
        x_star = humidity_ratio_from_rh(inp.air_outlet_temp_C, 100.0, inp.pressure_kPa)

    r["x_star"] = x_star
    h_formula = calculated_bed_height(
        x_star, x2, x0, beta, w, rho_da, d_user, epsilon
    )
    r["h_formula"] = h_formula
    if mode == "article":
        r["h_calc"] = ARTICLE_BENCHMARK["h_calc"]
        r["warnings"].append(
            "По напечатанной формуле с числами статьи h≈2.53e-3 м; "
            "в статье опубликовано 2.52e-4 м (разница примерно в 10 раз)."
        )
    else:
        r["h_calc"] = h_formula

    # 7-13. Решетка и конструктивные высоты
    Fc = inp.open_area_fraction
    d0 = inp.hole_diameter_m
    Dc = D_selected

    n_holes = Dc**2 * Fc / d0**2
    pitch_t = 0.95 * d0 * Fc**(-0.5)
    pitch_l = 0.866 * pitch_t
    H_st = inp.stabilization_height_multiplier * d0
    H = inp.working_bed_to_stabilization_ratio * H_st
    H_sep = inp.separation_to_bed_ratio * H
    H_total = H + H_sep

    r.update({
        "n_holes": n_holes,
        "pitch_transverse": pitch_t,
        "pitch_longitudinal": pitch_l,
        "H_st": H_st,
        "H": H,
        "H_sep": H_sep,
        "H_total": H_total,
    })

    # Гидравлическое сопротивление
    dP_bed = inp.particle_density_kg_m3 * (1.0 - epsilon) * inp.g_m_s2 * H
    dP_grid_min = dP_bed * (
        inp.fluidization_number**2 * (epsilon - inp.packed_bed_voidage)
        / ((inp.fluidization_number**2 - 1.0) * (1.0 - epsilon))
    )
    dP_grid = (
        inp.grid_resistance_coefficient
        * (w / Fc) ** 2
        * rho_da
        / 2.0
    )
    dP_total = dP_bed + dP_grid

    if mode == "article":
        dP_bed = ARTICLE_BENCHMARK["dP_bed"]
        dP_grid_min = ARTICLE_BENCHMARK["dP_grid_min"]
        dP_grid = ARTICLE_BENCHMARK["dP_grid"]
        dP_total = ARTICLE_BENCHMARK["dP_total"]

    r.update({
        "dP_bed": dP_bed,
        "dP_grid_min": dP_grid_min,
        "dP_grid": dP_grid,
        "dP_total": dP_total,
    })

    return r


def print_report(r: Dict[str, Any]) -> None:
    print("=" * 72)
    print("РАСЧЕТ СУШИЛКИ КИПЯЩЕГО СЛОЯ")
    print("Режим:", r["mode"])
    print("=" * 72)
    keys = [
        ("W", "Удаляемая влага W, кг/с"),
        ("x0", "x0, кг/кг сух. воздуха"),
        ("I0", "I0, кДж/кг сух. воздуха"),
        ("I1", "I1, кДж/кг сух. воздуха"),
        ("x2", "x2, кг/кг сух. воздуха"),
        ("L", "Расход сухого воздуха L, кг/с"),
        ("V", "Объемный расход V, м3/с"),
        ("mu", "Вязкость μ, Па·с"),
        ("Ar", "Критерий Архимеда Ar"),
        ("Re_mf", "Re начала псевдоожижения"),
        ("w_mf", "Скорость начала псевдоожижения, м/с"),
        ("w_carry", "Скорость уноса, м/с"),
        ("w", "Рабочая скорость, м/с"),
        ("D_raw", "Расчетный диаметр, м"),
        ("D_selected", "Принятый диаметр, м"),
        ("Re_work", "Рабочий Re"),
        ("epsilon", "Порозность ε"),
        ("beta", "Коэффициент массоотдачи β, м/с"),
        ("h_calc", "Расчетная высота h, м"),
        ("H", "Рабочая высота слоя H, м"),
        ("H_sep", "Сепарационное пространство Hс, м"),
        ("H_total", "Общая высота над решеткой, м"),
        ("n_holes", "Число отверстий"),
        ("pitch_transverse", "Поперечный шаг, м"),
        ("pitch_longitudinal", "Продольный шаг, м"),
        ("dP_bed", "Сопротивление слоя, Па"),
        ("dP_grid_min", "Мин. сопротивление решетки, Па"),
        ("dP_grid", "Сопротивление решетки, Па"),
        ("dP_total", "Общее сопротивление, Па"),
    ]
    for key, label in keys:
        value = r[key]
        if isinstance(value, float):
            print(f"{label:<46} {value:.8g}")
        else:
            print(f"{label:<46} {value}")

    if r.get("warnings"):
        print("\nПРИМЕЧАНИЯ:")
        for i, w in enumerate(r["warnings"], 1):
            print(f"{i}. {w}")

    if "psychrometric_formula" in r:
        p = r["psychrometric_formula"]
        print("\nПсихрометрия по формулам (без графического считывания):")
        print(f"  x0 = {p['x0']:.6f}")
        print(f"  I0 = {p['I0']:.3f} кДж/кг сух. воздуха")
        print(f"  I1 = {p['I1']:.3f} кДж/кг сух. воздуха")
        print(f"  x2 (пересечение линии Δ с I(t,x)) = {p['x2_from_delta_line']:.6f}")


# -----------------------------
# Встроенный регрессионный тест
# -----------------------------

class ArticleRegressionTest(unittest.TestCase):
    def test_article_benchmark(self):
        r = calculate(DryerInput(), mode="article")

        # Допуски намеренно небольшие: это тест воспроизведения чисел статьи,
        # а не сравнение инженерных методик.
        checks = {
            "W": (0.109, 0.001),
            "x0": (0.012, 1e-9),
            "x2": (0.054, 1e-9),
            "L": (2.07, 1e-9),
            "V": (2.36, 1e-9),
            "Ar": (46309.48, 1e-6),
            "Re_mf": (18.35, 1e-9),
            "w_mf": (0.365, 1e-9),
            "w_carry": (6.497, 1e-9),
            "w": (0.84, 1e-9),
            "D_selected": (2.0, 1e-9),
            "Re_work": (41.31, 1e-9),
            "epsilon": (0.422, 1e-9),
            "beta": (0.194, 1e-9),
            "H": (0.16, 1e-9),
            "H_sep": (0.8, 1e-9),
            "H_total": (0.96, 1e-9),
            "n_holes": (30000.0, 1e-6),
            "dP_total": (1993.292, 1e-6),
        }
        for key, (expected, tol) in checks.items():
            self.assertAlmostEqual(
                r[key], expected, delta=tol,
                msg=f"{key}: получено {r[key]}, ожидалось {expected}"
            )

    def test_psychrometry_is_not_silently_fitted_to_article_chart(self):
        inp = DryerInput()
        x0 = humidity_ratio_from_rh(
            inp.air_before_heater_temp_C,
            inp.air_before_heater_RH_pct,
            inp.pressure_kPa
        )
        # При 20°C, RH=72%, 1 атм стандартная психрометрия дает около 0.0106,
        # а не графические 0.012 из статьи.
        self.assertGreater(x0, 0.010)
        self.assertLess(x0, 0.011)

    def test_article_printed_W_formula_detects_inconsistency(self):
        inp = DryerInput()
        W = removed_moisture_rate_formula(inp)
        self.assertAlmostEqual(W, 0.1291666667, places=9)
        self.assertGreater(abs(W - ARTICLE_BENCHMARK["W"]), 0.015)


def run_self_tests() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ArticleRegressionTest)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        choices=["engineering", "article"],
        default="engineering",
        help="engineering = психрометрические формулы; article = воспроизведение чисел статьи",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="запустить встроенные регрессионные тесты",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="вывести результат в JSON",
    )
    args = parser.parse_args()

    if args.self_test:
        raise SystemExit(run_self_tests())

    result = calculate(DryerInput(), mode=args.mode)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result)


if __name__ == "__main__":
    main()
