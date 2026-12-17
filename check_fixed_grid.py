"""Проверка фиксированной решётки при постоянном объёмном расходе."""
import csv
import os
from pathlib import Path
from math import pi
os.environ.setdefault('MPLCONFIGDIR', '/tmp/dryer-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from dryer_calculator import DryerInput, calculate, printed_voidage_formula

out = Path(__file__).resolve().parent/'sweep_results'
p = DryerInput()
b = calculate(p)
n = round(b['n_holes'])
rows = []
with (out/'03b_Fc_Dc_fixed_n.csv').open(encoding='utf-8-sig') as f:
    diameters = [float(r['Dc_m']) for r in csv.DictReader(f)]

def evaluate(d):
    fc = n*p.hole_diameter_m**2/d**2
    w = b['V']/(pi*d*d/4)
    k = w/b['w_mf']
    re = w*p.particle_diameter_mm/1000*b['rho_da']/b['mu']
    eps = printed_voidage_formula(re, b['Ar'])
    dp = p.grid_resistance_coefficient*(w/fc)**2*b['rho_da']/2
    valid = k > 1 and p.packed_bed_voidage < eps < 1
    bed = p.particle_density_kg_m3*(1-eps)*p.g_m_s2*b['H']
    minimum = bed*k*k*(eps-p.packed_bed_voidage)/((k*k-1)*(1-eps)) if valid else float('nan')
    speed_ok = b['w_mf'] < w < b['w_carry']
    ok = valid and speed_ok and dp >= minimum
    return dict(Dc_m=d, Fc=fc, velocity_m_s=w, K=k, epsilon=eps,
                dP_grid_Pa=dp, dP_grid_min_Pa=minimum,
                speed_ok=speed_ok, formula_domain_ok=valid, passes_checks=ok)
rows = [evaluate(d) for d in diameters]
with (out/'03c_operating_checks.csv').open('w', newline='', encoding='utf-8-sig') as f:
    writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
# Locate transitions by bisection; acceptance is evaluated directly at every step.
xs=[diameters[0]+(diameters[-1]-diameters[0])*i/10000 for i in range(10001)]
bounds=[]
for a,c in zip(xs,xs[1:]):
    if evaluate(a)['passes_checks'] != evaluate(c)['passes_checks']:
        left,right=a,c
        state=evaluate(left)['passes_checks']
        for _ in range(50):
            mid=(left+right)/2
            if evaluate(mid)['passes_checks']==state: left=mid
            else: right=mid
        bounds.append((left+right)/2)
edges=[xs[0]]+bounds+[xs[-1]]
intervals=[(a,c) for a,c in zip(edges,edges[1:]) if evaluate((a+c)/2)['passes_checks']]
fig,axes=plt.subplots(3,1,figsize=(9,11),layout='constrained')
for ax in axes:
    for a,c in intervals: ax.axvspan(a,c,color='green',alpha=.14)
    ax.grid(alpha=.3); ax.set_xlabel('Диаметр сушилки Dc, м')
axes[0].plot(diameters,[100*r['Fc'] for r in rows]); axes[0].set_ylabel('Fc, %')
axes[1].plot(diameters,[r['velocity_m_s'] for r in rows],label='Рабочая скорость')
axes[1].axhline(b['w_mf'],color='orange',label='Начало псевдоожижения')
axes[1].axhline(b['w_carry'],color='red',label='Скорость уноса'); axes[1].set_ylabel('Скорость, м/с'); axes[1].legend()
axes[2].plot(diameters,[r['dP_grid_Pa'] for r in rows],label='Сопротивление решётки')
axes[2].plot(diameters,[r['dP_grid_min_Pa'] for r in rows],label='Расчётный минимум')
axes[2].set(yscale='log',ylabel='Сопротивление, Па'); axes[2].legend()
fig.suptitle('Постоянный расход воздуха; зелёный — выполнение выбранных проверок')
for ext in ('png','pdf'): fig.savefig(out/f'03c_operating_checks.{ext}',dpi=180)
plt.close(fig)
report=f'''# Проверка участка Fc(Dc)

Фиксированы расход V={b['V']:.6f} м³/с, n={n}, d0=2 мм, свойства газа и частиц из базового engineering-расчёта, H={b['H']} м. Температуры и влагосодержание не пересчитываются. Это проверка гидродинамики при постоянном расходе, а не изменение производительности.

При каждом Dc вычислены Fc=n·d0²/Dc², w=4V/(πDc²), K=w/w_mf, Re и порозность по существующей модели. Сопротивления вычислены по формулам dryer_calculator.py. Использована точная площадь круга π/4 вместо округления 0,785 в исходном калькуляторе.

Критерии: w_mf < w < w_carry; packed_bed_voidage < epsilon < 1; K > 1; dP_grid >= dP_grid_min. Вне области применимости выражения для минимума в CSV записано nan, такие точки не считаются прошедшими проверки.

w_mf={b['w_mf']:.6f} м/с; w_carry={b['w_carry']:.6f} м/с.
При фиксированных V, n, d0 скорость в отверстиях постоянна, поэтому сопротивление решётки постоянно: {rows[0]['dP_grid_Pa']:.3f} Па.

Участки, проходящие проверки в исследованном диапазоне (м): {intervals}.
Границы найдены численно; точность модели существенно ниже точности поиска.

Базовая точка: {evaluate(b['D_selected'])}.

Зелёная область означает только выполнение перечисленных условий в текущей модели. Не проверены прочность, расположение отверстий, равномерность распределения воздуха, кинетика сушки и время пребывания. Не устранены ранее найденные проблемы теплового баланса и корреляций. Это не подтверждение промышленной работоспособности. Рекомендации по диапазону Fc и K не использованы как дополнительные ограничения.

Воспроизведение: `.venv/bin/python generate_fixed_grid.py`, затем `.venv/bin/python check_fixed_grid.py`.
'''
(out/'03c_description.md').write_text(report,encoding='utf-8')
print(report)
