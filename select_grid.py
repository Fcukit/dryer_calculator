"""Предварительный подбор решётки по текущей гидродинамической модели."""
import os, csv
from math import pi, sqrt, floor, ceil
from pathlib import Path
os.environ.setdefault('MPLCONFIGDIR','/tmp/dryer-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from dryer_calculator import DryerInput, calculate, printed_voidage_formula

out=Path(__file__).resolve().parent/'sweep_results'
out.mkdir(exist_ok=True)
p=DryerInput(); b=calculate(p)
d=b['D_selected']; d0=p.hole_diameter_m
w=4*b['V']/(pi*d*d); k=w/b['w_mf']
eps=printed_voidage_formula(w*(p.particle_diameter_mm/1000)*b['rho_da']/b['mu'], b['Ar'])
bed=p.particle_density_kg_m3*(1-eps)*p.g_m_s2*b['H']
minimum=bed*k*k*(eps-p.packed_bed_voidage)/((k*k-1)*(1-eps))
fc_max=w*sqrt(p.grid_resistance_coefficient*b['rho_da']/(2*minimum))
nmax=floor(fc_max*d*d/d0**2)
nmin=ceil(.02*d*d/d0**2)
# 10% — явно выбранный сценарий запаса, не норматив.
n_margin=floor(nmax/sqrt(1.1))

def row(n):
    fc=n*d0*d0/(d*d)
    pressure=p.grid_resistance_coefficient*b['rho_da']*(w/fc)**2/2
    return dict(n=n,Fc=fc,dP_grid_Pa=pressure,dP_min_Pa=minimum,
                margin_pct=100*(pressure/minimum-1),dP_bed_and_grid_Pa=bed+pressure,
                pitch_transverse_mm=.95*d0*fc**(-.5)*1000,
                passes=pressure>=minimum and .02<=fc<=.1 and b['w_mf']<w<b['w_carry'])
ns=sorted(set([round(b['n_holes']),nmax,n_margin]+[round(nmin+(round(b['n_holes'])-nmin)*i/100) for i in range(101)]))
rows=[row(n) for n in ns]
with (out/'04_grid_selection.csv').open('w',newline='',encoding='utf-8-sig') as f:
    wr=csv.DictWriter(f,fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
assert row(nmax)['dP_grid_Pa']>=minimum
assert row(nmax+1)['dP_grid_Pa']<minimum
assert row(n_margin)['margin_pct']>=10
fig,ax=plt.subplots(figsize=(9,5),layout='constrained')
ax.plot(ns,[r['dP_grid_Pa'] for r in rows],label='Сопротивление решётки')
ax.axhline(minimum,color='red',label='Расчётный минимум')
ax.axvspan(nmin,nmax,color='green',alpha=.15,label='Проходит выбранные проверки')
ax.scatter([n_margin],[row(n_margin)['dP_grid_Pa']],label='Сценарий с запасом 10%')
ax.set(xlabel='Число отверстий n при d0=2 мм',ylabel='Сопротивление, Па',title=f'Подбор решётки при Dc={d:.3f} м, V={b["V"]:.3f} м³/с')
ax.grid(alpha=.3); ax.legend()
for ext in ('png','pdf'): fig.savefig(out/f'04_grid_selection.{ext}',dpi=180)
plt.close(fig)
report=f'''# Предварительный подбор числа отверстий

## Условия

Dc={d:.6f} м, V={b['V']:.6f} м³/с, d0=2 мм, H={b['H']} м. Свойства газа и материала взяты из базового engineering-расчёта. Использована точная площадь круга. Изменяется только число отверстий и соответствующая Fc. Это подбор в базовой точке, а не одна решётка для всего диапазона диаметров.

## Проверенные выражения

Fc=n·d0²/Dc²; w=4V/(πDc²); K=w/w_mf.

ΔPсл=ρч(1−ε)gH.

ΔPmin=ΔPсл·K²(ε−ε0)/[(K²−1)(1−ε)].

ΔPреш=ζρ(w/Fc)²/2.

Размерность обоих сопротивлений — Па. При K>1 и ε0<ε<1 минимум положителен. При K→1+ выражение становится сингулярным; его нельзя применять ниже начала псевдоожижения. Размерностная корректность не подтверждает точность эмпирической корреляции порозности.

Из условия ΔPреш≥ΔPmin получаем Fc≤w·sqrt(ζρ/(2ΔPmin))={fc_max:.8f}.

Предел числа отверстий n≤floor(Fc_max·Dc²/d0²)={nmax}. Дополнительно принят указанный в статье диапазон Fc=0,02–0,1; с ним допустимы целые n от {nmin} до {nmax} по выбранным условиям. Уменьшение n повышает сопротивление и требуемый напор; выбирать минимальное n без иных критериев не следует.

## Варианты

| Вариант | n | Fc, % | ΔPреш, Па | Запас к минимуму, % |
|---|---:|---:|---:|---:|
'''
for label,n in [('Исходный',round(b['n_holes'])),('Граничный',nmax),('Сценарий запаса 10%',n_margin)]:
    r=row(n); report+=f"| {label} | {n} | {100*r['Fc']:.4f} | {r['dP_grid_Pa']:.2f} | {r['margin_pct']:.3f} |\n"
r=row(n_margin)
report+=f'''
Для сценария запаса поперечный шаг по приближённой формуле программы составляет {r['pitch_transverse_mm']:.3f} мм. Реальное количество отверстий после раскладки на круге с краевой зоной потребуется уточнить. Сумма сопротивлений слоя и решётки {r['dP_bed_and_grid_Pa']:.2f} Па не включает воздуховоды, циклон и прочие элементы.

Запас 10% выбран для сравнения вариантов; это не норматив и не подтверждённый запас надёжности. Диаметр отверстий не меняется: в текущем коде его изменение также меняет H и H_sep, поэтому такой подбор потребовал бы одновременного пересчёта высот.

## Источник и ограничения

Статья: https://scienceforum.ru/2017/article/2017035948 — в HTML указан диапазон Fc=0,02–0,1. Локальный PDF [35948.pdf](../references/35948.pdf) теперь проверен: формула минимального сопротивления на странице 10 совпадает с кодом, но подстановка статьи даёт 63,87 Па вместо напечатанных 490,05 Па. Порозность статьи также не согласована с её формулой. Подробности в article_pdf_review.md. Минимум около 747 Па в данном подборе относится к инженерной порозности, а не к подстановке статьи.

Тепловой баланс и x_star в dryer_calculator.py не исправлялись. В частности, q_loss с множителем W имеет размерность мощности, но используется в удельном балансе; x_star берётся при температуре выхода вместо пересечения линии сушки с насыщением. Поэтому расход V и результаты подбора условны. Корреляция порозности также требует независимой проверки. Подбор не подтверждает прочность, равномерность распределения воздуха, время пребывания и качество сушки.

Проверки скрипта: граничное n проходит по сопротивлению; n+1 не проходит; вариант запаса обеспечивает не менее 10% по используемой формуле.

Повторный запуск: `.venv/bin/python select_grid.py`.
'''
(out/'04_grid_selection.md').write_text(report,encoding='utf-8')
print(report)
