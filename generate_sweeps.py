#!/usr/bin/env python3
"""Воспроизводимые прогоны существующей модели без изменения её формул."""
import csv
import os
from dataclasses import replace
from pathlib import Path

os.environ.setdefault('MPLCONFIGDIR', '/tmp/dryer-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from dryer_calculator import DryerInput, calculate

OUT = Path(__file__).resolve().parent / 'sweep_results'


def linspace(a, b, n=61):
    return [a + (b-a)*i/(n-1) for i in range(n)]


def main():
    OUT.mkdir(exist_ok=True)
    base = DryerInput()
    specs = [
        ('01_Dc_Gk', 'dry_productivity_kg_s', linspace(.1, 2.0),
         'Gk_kg_s', 'Dc_m', 'Производительность Gk, кг/с', 'Диаметр сушилки Dc, м',
         lambda p, r: (p.dry_productivity_kg_s, r['D_selected'])),
        ('02_n_Dc', 'dry_productivity_kg_s', linspace(.1, 2.0),
         'Dc_m', 'n', 'Диаметр сушилки Dc, м', 'Число отверстий n',
         lambda p, r: (r['D_selected'], r['n_holes'])),
        ('03_Fc_Dc', 'dry_productivity_kg_s', linspace(.1, 2.0),
         'Dc_m', 'Fc', 'Диаметр сушилки Dc, м', 'Доля живого сечения Fc',
         lambda p, r: (r['D_selected'], p.open_area_fraction)),
        ('04_h_dc', 'particle_diameter_mm', linspace(.1, .4),
         'dc_mm', 'h_m', 'Средний диаметр частиц dc, мм', 'Расчётная высота слоя h, м',
         lambda p, r: (p.particle_diameter_mm, r['h_calc'])),
        ('05_Hc_d0', 'hole_diameter_m', linspace(.001, .005),
         'd0_mm', 'Hc_m', 'Диаметр отверстий d0, мм', 'Высота сепарационного пространства Hc, м',
         lambda p, r: (p.hole_diameter_m*1000, r['H_sep'])),
    ]
    combined, axes = plt.subplots(3, 2, figsize=(12, 13), layout='constrained')
    for spec, ax_all in zip(specs, axes.flat):
        name, field, values, xkey, ykey, xlabel, ylabel, extract = spec
        rows = []
        for value in values:
            inp = replace(base, **{field: value})
            result = calculate(inp, mode='engineering')
            x, y = extract(inp, result)
            rows.append({xkey: x, ykey: y, 'sweep_input': value,
                         'dP_grid_Pa': result['dP_grid'],
                         'dP_grid_min_Pa': result['dP_grid_min'],
                         'grid_meets_minimum': result['dP_grid'] >= result['dP_grid_min']})
        with (OUT / (name+'.csv')).open('w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        fig, ax = plt.subplots(figsize=(8, 5), layout='constrained')
        for target in (ax, ax_all):
            target.plot([r[xkey] for r in rows], [r[ykey] for r in rows], linewidth=2)
            target.set(xlabel=xlabel, ylabel=ylabel)
            target.grid(alpha=.3)
            if name.startswith('03'):
                target.set_ylim(.025, .035)
                target.set_title('Fc = 0,03 задано во всех прогонах')
        fig.savefig(OUT / (name+'.png'), dpi=180)
        fig.savefig(OUT / (name+'.svg'))
        plt.close(fig)
        print(f'{name}: {len(rows)} точек; {xkey}: {rows[0][xkey]:.6g} … {rows[-1][xkey]:.6g}; {ykey}: {rows[0][ykey]:.6g} … {rows[-1][ykey]:.6g}')
    axes.flat[-1].axis('off')
    combined.suptitle('Прогоны dryer_calculator.py — режим engineering')
    combined.savefig(OUT / 'all_dependencies.png', dpi=180)
    combined.savefig(OUT / 'all_dependencies.pdf')
    plt.close(combined)


if __name__ == '__main__':
    main()
