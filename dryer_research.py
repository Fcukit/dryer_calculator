"""Research model v1. See scientific_report/METHOD.md for assumptions and sources.

Independent of legacy calculate(): article/engineering remain reproducible.
The ideal transfer height is NOT a validated drying-bed design height.
"""
from dataclasses import dataclass, asdict
from math import isfinite, sqrt, pi, log
from dryer_calculator import saturation_pressure_water_kPa


@dataclass(frozen=True)
class ResearchInput:
    product_kg_s: float = .7  # Total discharged product, including residual water
    moisture_in: float = .16  # Wet basis, fraction
    moisture_out: float = .005
    particle_mm: float = 1.2
    particle_density: float = 1500.  # Article scenario, NOT a verified sand property
    solid_cp: float = .8
    material_in_C: float = 20.
    air_in_C: float = 20.
    rh_in: float = .72
    hot_air_C: float = 150.
    exhaust_C: float = 70.
    product_C: float = 68.
    pressure_kPa: float = 101.325
    heat_loss_fraction: float = .1
    fluidization_number: float = 2.3
    hole_m: float = .002
    open_fraction: float = .03
    grid_zeta: float = 1.75
    packed_voidage: float = .4
    voidage_exponent: float = .21
    diffusion_20: float = 21.9e-6
    diffusion_exponent: float = 1.5
    transfer_efficiency: float = 1.  # Explicit sensitivity, not calibrated
    g: float = 9.81


RDA = 287.042
RATIO = .621945
CPA, CPV, CW, R0 = 1.006, 1.86, 4.19, 2501.


def humidity(t, rh, pressure):
    pv = rh * saturation_pressure_water_kPa(t)
    if not 0 <= rh <= 1 or not 0 < pressure or pv >= pressure:
        raise ValueError('Invalid humidity state')
    return RATIO * pv / (pressure-pv)


def enthalpy(t, x):
    return CPA*t + x*(R0+CPV*t)


def specific_volume(t, x, pressure):
    return RDA*(t+273.15)*(1+x/RATIO)/(pressure*1000)


def diffusion(t, pressure, p):
    # Reference temperature and pressure exactly reproduce D20.
    return p.diffusion_20*((t+273.15)/293.15)**p.diffusion_exponent*101.325/pressure


def bisect(function, lo, hi):
    fl, fh = function(lo), function(hi)
    if fl*fh > 0:
        raise ValueError('No bracketed equilibrium root')
    for _ in range(90):
        mid = (lo+hi)/2
        fm = function(mid)
        if fl*fm <= 0:
            hi = mid
        else:
            lo, fl = mid, fm
    return (lo+hi)/2


def calculate(p=ResearchInput()):
    if not all(isfinite(v) for v in asdict(p).values()):
        raise ValueError('All inputs must be finite')
    for name in ('product_kg_s','particle_mm','particle_density','solid_cp',
                 'pressure_kPa','hole_m','grid_zeta','diffusion_20','g'):
        if getattr(p,name) <= 0:
            raise ValueError(f'{name} must be positive')
    if not 0 <= p.moisture_out < p.moisture_in < 1:
        raise ValueError('Require 0 <= moisture_out < moisture_in < 1 (wet basis)')
    if not 0 <= p.rh_in <= 1 or not 0 <= p.heat_loss_fraction < 1:
        raise ValueError('Invalid humidity or heat loss fraction')
    if not 0 < p.open_fraction < 1 or not 0 < p.packed_voidage < 1:
        raise ValueError('Invalid grid/bed fraction')
    if not 0 < p.transfer_efficiency <= 1 or not 0 < p.voidage_exponent < 1:
        raise ValueError('Invalid transfer efficiency or voidage exponent')
    if not 1 < p.fluidization_number or not p.hot_air_C > p.exhaust_C:
        raise ValueError('Require K > 1 and hot_air > exhaust')
    if not all(.01 <= t <= 200 for t in
               (p.air_in_C,p.hot_air_C,p.exhaust_C,p.product_C,p.material_in_C)):
        raise ValueError('Research implementation supports 0.01..200 C')

    solid = p.product_kg_s*(1-p.moisture_out)
    feed = solid/(1-p.moisture_in)
    water_in = feed*p.moisture_in
    water_out = p.product_kg_s*p.moisture_out
    W = water_in-water_out
    hs_in = (solid*p.solid_cp + water_in*CW)*p.material_in_C
    hs_out = (solid*p.solid_cp + water_out*CW)*p.product_C
    qloss = p.heat_loss_fraction*W*(R0+CPV*p.exhaust_C)
    delta = (hs_out-hs_in+qloss)/W
    x1 = humidity(p.air_in_C,p.rh_in,p.pressure_kPa)
    I1 = enthalpy(p.hot_air_C,x1)
    # Independently assembled total material/air enthalpy balance.
    L = (W*(R0+CPV*p.exhaust_C)+hs_out-hs_in+qloss)/(
        (CPA+CPV*x1)*(p.hot_air_C-p.exhaust_C))
    if L <= 0:
        raise ValueError('No positive drying-air flow')
    x2 = x1+W/L
    pv2 = p.pressure_kPa*x2/(RATIO+x2)
    rh2 = pv2/saturation_pressure_water_kPa(p.exhaust_C)
    if rh2 >= 1:
        raise ValueError('Calculated exhaust is saturated/supersaturated')
    def sat_line(t):
        xs = humidity(t,1,p.pressure_kPa)
        return enthalpy(t,xs)+delta*(xs-x1)-I1
    upper = p.exhaust_C
    while saturation_pressure_water_kPa(upper) >= p.pressure_kPa:
        upper -= .1
        if upper <= .01:
            raise ValueError('No liquid-water saturation bracket')
    ts = bisect(sat_line,.01,upper)
    xs = humidity(ts,1,p.pressure_kPa)
    if not xs > x2 > x1:
        raise ValueError('No positive ideal mass-transfer driving force')
    tm = (p.hot_air_C+p.exhaust_C)/2
    xm = (x1+x2)/2
    volume = specific_volume(tm,xm,p.pressure_kPa)
    rho = (1+xm)/volume
    if p.particle_density <= rho:
        raise ValueError('Particle density must exceed gas density')
    mu = 17.3e-6*((273.15+124)/(tm+273.15+124))*((tm+273.15)/273.15)**1.5
    d = p.particle_mm/1000
    ar = d**3*rho*(p.particle_density-rho)*p.g/mu**2
    remf = ar/(1400+5.22*sqrt(ar))
    ret = ar/(18+.61*sqrt(ar))
    umf, ut = remf*mu/(rho*d), ret*mu/(rho*d)
    u = p.fluidization_number*umf
    re = u*rho*d/mu
    eps = ((18*re+.36*re*re)/ar)**p.voidage_exponent
    if not p.packed_voidage < eps < 1 or u >= ut:
        raise ValueError('Outside assumed fluidization/voidage domain')
    V = L*volume
    area = V/u
    dc = sqrt(4*area/pi)
    D = diffusion(tm,p.pressure_kPa,p)
    sc = mu/(rho*D)
    sh = 2+.6*sqrt(re)*sc**(1/3)
    beta = sh*D/d
    av = 6*(1-eps)/d
    ntu = log((xs-x1)/(xs-x2))
    # j_w=eta*k_c*rho_da*(x*-x), L/A=u*rho_da: rho_da cancels.
    h_ideal = u*ntu/(p.transfer_efficiency*beta*av)
    H = 80*p.hole_m
    Hc = 5*H
    dpbed = (p.particle_density-rho)*(1-eps)*p.g*H
    dpmin = dpbed*p.fluidization_number**2*(eps-p.packed_voidage)/(
        (p.fluidization_number**2-1)*(1-eps))
    dpgrid = p.grid_zeta*rho*(u/p.open_fraction)**2/2
    vin = specific_volume(p.hot_air_C,x1,p.pressure_kPa)
    vout = specific_volume(p.exhaust_C,x2,p.pressure_kPa)
    uin, uout = L*vin/area, L*vout/area
    warnings = [
        'Research scenario; not experimentally validated for sand.',
        'Particle density 1500 kg/m3 is inherited as a scenario, not a measured property.',
        'h_ideal is an external-transfer estimate, not a required drying-bed height.',
        'Hydrodynamics and grid pressure use mean gas properties; local profiles are unresolved.',
        'Minimum grid pressure criterion is retained from the original article; applicability unvalidated.',
    ]
    if h_ideal < d:
        warnings.append('Ideal transfer height is smaller than one particle: continuum bed-height interpretation invalid')
    if dpgrid < dpmin:
        warnings.append('Grid resistance below model minimum')
    return dict(input=asdict(p),model='research_v1',warnings=warnings,
                solid_kg_s=solid,feed_kg_s=feed,W=W,L=L,x1=x1,x2=x2,
                I1=I1,I2=enthalpy(p.exhaust_C,x2),delta=delta,Q_loss_kW=qloss,
                heater_kW=L*(I1-enthalpy(p.air_in_C,x1)),rh_out=rh2,
                t_star_C=ts,x_star=xs,V=V,rho_g=rho,mu=mu,Ar=ar,Re=re,
                w_mf=umf,w_carry=ut,w=u,w_in=uin,w_out=uout,
                epsilon=eps,D_diff=D,Sc=sc,Sh=sh,beta=beta,NTU=ntu,
                h_ideal=h_ideal,h_over_particle=h_ideal/d,subparticle_height=h_ideal<d,
                H=H,H_sep=Hc,Dc=dc,
                n=dc*dc*p.open_fraction/p.hole_m**2,Fc=p.open_fraction,
                dP_grid=dpgrid,dP_grid_min=dpmin,dP_bed=dpbed,
                dP_total=dpgrid+dpbed,grid_passes=dpgrid>=dpmin,
                material_mass_residual=feed-p.product_kg_s-W,
                moisture_residual=L*(x2-x1)-W,
                energy_residual_kW=L*I1+hs_in-L*enthalpy(p.exhaust_C,x2)-hs_out-qloss,
                saturation_line_residual=sat_line(ts))


if __name__ == '__main__':
    import json
    print(json.dumps(calculate(),ensure_ascii=False,indent=2,allow_nan=False))
