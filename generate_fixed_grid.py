#!/usr/bin/env python3
"""Fc(Dc) при фиксированной геометрии отверстий решётки."""
import csv
import os
from pathlib import Path
os.environ.setdefault('MPLCONFIGDIR', '/tmp/dryer-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from dryer_calculator import DryerInput, calculate

out = Path(__file__).resolve().parent / 'sweep_results'
out.mkdir(exist_ok=True)
p = DryerInput()
r = calculate(p, 'engineering')
n = round(r['n_holes'])
d0 = p.hole_diameter_m
lo = calculate(DryerInput(dry_productivity_kg_s=.1), 'engineering')['D_selected']
hi = calculate(DryerInput(dry_productivity_kg_s=2), 'engineering')['D_selected']
rows = []
for i in range(61):
    dc = lo + (hi-lo)*i/60
    fc = n*d0**2/dc**2
    rows.append({'Dc_m': dc, 'Fc': fc, 'Fc_pct': 100*fc,
                 'n_fixed': n, 'd0_m': d0})
assert all(0 < row['Fc'] < 1 for row in rows)
assert all(a['Fc'] > b['Fc'] for a, b in zip(rows, rows[1:]))
with (out/'03b_Fc_Dc_fixed_n.csv').open('w', newline='', encoding='utf-8-sig') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
fig, (ax, note_ax) = plt.subplots(2, 1, figsize=(9, 8), layout='constrained', gridspec_kw={'height_ratios':[3,1.3]})
note_ax.axis('off')
note_ax.text(0,.95, f'Базовая точка: Gk=0,7 кг/с, Dc={r["D_selected"]:.3f} м, Fc≈3%.\nПо ней зафиксированы n={n} и d0=2 мм; далее меняется только Dc.\nКрасная точка — исходный расчёт, не эксперимент и не оптимум.\nГеометрическая зависимость: пригодность решётки здесь не проверяется.\nВерсия: исходный engineering; новый расчёт — в scientific_report.', va='top',fontsize=10,linespacing=1.5)
ax.plot([a['Dc_m'] for a in rows], [a['Fc_pct'] for a in rows], label='Постоянные n и d0')
ax.scatter([r['D_selected']], [100*n*d0**2/r['D_selected']**2], label='Базовая точка', color='tab:red')
ax.set(xlabel='Диаметр сушилки Dc, м', ylabel='Доля живого сечения Fc, %',
       title=f'Fc = n·d0² / Dc²; n = {n}, d0 = {d0*1000:g} мм')
ax.grid(alpha=.3); ax.legend()
for ext in ('png', 'svg', 'pdf'):
    fig.savefig(out/f'03b_Fc_Dc_fixed_n.{ext}', dpi=180)
plt.close(fig)
text = f'''# Зависимость Fc(Dc) при постоянном числе отверстий

Это дополнительный геометрический сценарий. Исходный график с постоянной Fc=0,03 сохранён.

## Исходные условия

Базовый расчёт dryer_calculator.py в режиме engineering при Gk=0,7 кг/с даёт Dc={r['D_selected']:.6f} м и n={r['n_holes']:.6f}. Число отверстий округлено до ближайшего целого: **n={n}**. Диаметр каждого отверстия фиксирован: **d0=2 мм**. Затем Dc независимо изменяется от {lo:.6f} до {hi:.6f} м (61 точка). Границы совпадают с диаметрами прежнего исследования Gk=0,1–2 кг/с, но промежуточные точки здесь равномерны по Dc.

## Формула и смысл

Fc — отношение суммарной площади отверстий к площади круглой решётки:

Fc = [n·π·d0²/4] / [π·Dc²/4] = n·d0²/Dc².

Диаметры в формуле выражены в метрах. На графике Fc показана в процентах; в CSV есть и безразмерная доля, и проценты.

При неизменной суммарной площади отверстий увеличение диаметра решётки уменьшает долю открытой площади. Поэтому Fc обратно пропорциональна квадрату Dc: увеличение Dc вдвое уменьшает Fc в четыре раза.

На концах диапазона Fc меняется от **{rows[0]['Fc_pct']:.4f}%** до **{rows[-1]['Fc_pct']:.4f}%**. В базовой точке Fc≈3%; небольшое отличие обусловлено округлением n.

## Границы интерпретации

Это геометрическая зависимость, а не полный повторный расчёт сушилки при каждом Dc. Производительность, скорость воздуха и гидравлическое сопротивление для новых диаметров здесь не подбираются. Не проверяются размещение отверстий, прочность решётки и допустимость режима псевдоожижения. Часть диапазона может выходить за рекомендуемые пределы Fc; график не означает пригодность всех вариантов для эксплуатации. Исходные ограничения инженерной модели сохраняются при выборе базовой точки.

Для полноценного подбора решётки необходимо дополнительно пересчитать расход и скорость воздуха, сопротивление и шаг отверстий.

Повторный запуск: `.venv/bin/python generate_fixed_grid.py`.
'''
(out/'03b_description.md').write_text(text, encoding='utf-8')
print(text)
