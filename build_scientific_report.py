"""Generate reproducible scientific-report data and figures (no GUI)."""
import csv
import json
import os
import hashlib
import platform
from pathlib import Path
from dataclasses import replace
from math import pi, sqrt
os.environ.setdefault('MPLCONFIGDIR','/tmp/dryer-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from dryer_research import ResearchInput, calculate
from dryer_calculator import DryerInput, calculate as legacy

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'scientific_report'
OUT.mkdir(exist_ok=True)
plt.rcParams.update({'font.size':11,'axes.spines.top':False,'axes.spines.right':False})

def lin(a,b,n=61): return [a+(b-a)*i/(n-1) for i in range(n)]
def write_csv(name,rows):
    with (OUT/(name+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def main():
    p=ResearchInput(); base=calculate(p); old=legacy(DryerInput())
    (OUT/'baseline.json').write_text(json.dumps(base,ensure_ascii=False,indent=2),encoding='utf-8')
    n_fixed=round(base['n'])
    product_runs=[calculate(replace(p,product_kg_s=g)) for g in lin(.1,2)]
    particle_runs=[calculate(replace(p,particle_mm=d)) for d in lin(.1,.4)]
    hole_runs=[calculate(replace(p,hole_m=d)) for d in lin(.001,.005)]
    fixed=[]
    for dc in lin(product_runs[0]['Dc'],product_runs[-1]['Dc']):
        fc=n_fixed*p.hole_m**2/dc**2
        u=base['V']/(pi*dc**2/4); k=u/base['w_mf']
        re=u*p.particle_mm/1000*base['rho_g']/base['mu']
        eps=((18*re+.36*re**2)/base['Ar'])**p.voidage_exponent
        dp=p.grid_zeta*base['rho_g']*(u/fc)**2/2
        domain=k>1 and p.packed_voidage<eps<1 and u<base['w_carry']
        dpmin=((p.particle_density-base['rho_g'])*p.g*base['H']*k*k*(eps-p.packed_voidage)/(k*k-1)) if domain else None
        fixed.append(dict(Dc=dc,Fc=fc,n=n_fixed,w=u,K=k,epsilon=eps,dP_grid=dp,dP_min=dpmin,
                          passes_selected_checks=domain and dp>=dpmin and .02<=fc<=.1))
    write_csv('03_Fc_Dc_fixed',fixed)
    def export(name,runs):
        write_csv(name,[{k:v for k,v in r.items() if k not in ('input','warnings','model')} | r['input'] for r in runs])
    export('01_02_productivity',product_runs)
    export('04_particle_size',particle_runs)
    export('05_holes',hole_runs)
    # Audit of all material/energy balances in full model sweeps.
    allruns=product_runs+particle_runs+hole_runs
    audit={k:max(abs(r[k]) for r in allruns) for k in
           ('material_mass_residual','moisture_residual','energy_residual_kW','saturation_line_residual')}
    (OUT/'balance_audit.json').write_text(json.dumps(audit,indent=2))
    assert audit['energy_residual_kW']<1e-9
    assert audit['moisture_residual']<1e-12
    specs=[
      ('01_Dc_Gk',[r['input']['product_kg_s'] for r in product_runs],[r['Dc'] for r in product_runs],
       'Производительность Gk, кг/с','Диаметр Dc, м','1. Диаметр сушилки'),
      ('02_n_Dc',[r['Dc'] for r in product_runs],[r['n'] for r in product_runs],
       'Диаметр Dc, м','Число отверстий n','2. Fc=3%, d0=2 мм'),
      ('03_Fc_Dc',[r['Dc'] for r in fixed],[100*r['Fc'] for r in fixed],
       'Диаметр Dc, м','Fc, %',f'3. n={n_fixed}, d0=2 мм; V постоянно'),
      ('04_h_dc',[r['input']['particle_mm'] for r in particle_runs],[r['h_ideal']*1000 for r in particle_runs],
       'Диаметр частиц dc, мм','Идеализированная высота hидеал, мм','4. Идеальная оценка: h < dc при η=1'),
      ('05_Hc_d0',[r['input']['hole_m']*1000 for r in hole_runs],[r['H_sep'] for r in hole_runs],
       'Диаметр отверстий d0, мм','Высота Hc, м','5. Принято Hc=400·d0'),
    ]
    notes = {
        '01_Dc_Gk': 'Меняется Gk — расход конечного продукта с остаточной водой.\nТемпературы, влажности, свойства частиц и K=2,3 фиксированы.\nРасчётная зависимость; экспериментальная проверка не проводилась.',
        '02_n_Dc': 'n = Fc·Dc²/d0²; Fc=0,03 и d0=2 мм постоянны.\nDc получен изменением Gk; n показано до округления.\nРазмещение отверстий и прочность решётки не проверены.',
        '03_Fc_Dc': f'Фиксированы n={n_fixed}, d0=2 мм, V={base["V"]:.3f} м³/с.\nЗелёные точки: umf<u<ut; 0,4<ε<1; ΔPреш≥ΔPmin; 2%≤Fc≤10%.\numf — начало псевдоожижения; ut — скорость уноса.\nЭто условия модели, не подтверждение работоспособности.\nКачество сушки, время пребывания и прочность не проверены.',
        '04_h_dc': 'При η=1 оценка h меньше диаметра частицы во всём диапазоне.\nЕё нельзя трактовать как рабочую высоту сплошного слоя.\nη=0,1 — условная чувствительность переноса, не калибровка.\nK=2,3 фиксировано; скорость и диаметр аппарата меняются.',
        '05_Hc_d0': 'Принято Hст=20d0; H=4Hст; Hc=5H, поэтому Hc=400d0.\nЛинейность следует из конструктивных допущений статьи.\nКинетика сушки и достаточность сепарации не проверены.',
    }
    combined=plt.figure(figsize=(15,19),layout='constrained')
    panels=combined.subfigures(3,2)
    axs=[]
    footers=[]
    for panel in panels.flat:
        aa=panel.subplots(2,1,gridspec_kw={'height_ratios':[3.2,1.4]})
        axs.append(aa[0]); footers.append(aa[1]); aa[1].axis('off')
    for (name,x,y,xlabel,ylabel,title),other,footer in zip(specs,axs,footers):
        fig,(ax,note_ax)=plt.subplots(2,1,figsize=(9.5,8),layout='constrained',gridspec_kw={'height_ratios':[3.2,1.4]})
        note_ax.axis('off')
        for note in (note_ax,footer):
            note.text(0,0.95,notes[name],va='top',fontsize=9,linespacing=1.5,transform=note.transAxes)
        for target in (ax,other):
            target.plot(x,y,label='Исследовательская модель v1')
            if name=='03_Fc_Dc':
                good=[r for r in fixed if r['passes_selected_checks']]
                target.scatter([r['Dc'] for r in good],[r['Fc']*100 for r in good],s=12,color='green',label='Выполняются расчётные ограничения*')
            if name=='04_h_dc':
                target.plot(x,[v/.1 for v in y],linestyle='--',label='Чувствительность: η=0,1')
            target.set(xlabel=xlabel,ylabel=ylabel,title=title)
            target.grid(alpha=.3)
            if name=='04_h_dc':
                target.plot(x,x,color='grey',linestyle=':',label='Высота одной частицы h=dc')
            if name.startswith(('03','04')): target.legend(fontsize=8)
        for ext in ('png','svg','pdf'): fig.savefig(OUT/f'{name}.{ext}',dpi=180)
        plt.close(fig)
    axs[-1].axis('off')
    axs[-1].text(0,.9,'Расчётные сценарии, не экспериментальные данные.\n\nGk=0,1–2 кг/с; dc=0,1–0,4 мм; d0=1–5 мм.\n\nПлотность частиц: сценарий 1500 кг/м³.\n\nДля графика 3 расход V фиксирован;\nв графике 2 меняется производительность.\n\nСмысл hидеал и ограничения: METHOD.md.',va='top',wrap=True)
    combined.savefig(OUT/'all_dependencies.png',dpi=180)
    combined.savefig(OUT/'all_dependencies.pdf')
    plt.close(combined)
    sensitivity=[]
    for name,changes in [('Базовый',{}),('Показатель порозности 0,12',{'voidage_exponent':.12}),
                         ('Потери 0%',{'heat_loss_fraction':0}),('Потери 20%',{'heat_loss_fraction':.2}),
                         ('Плотность +20%',{'particle_density':1800}),('Плотность -20%',{'particle_density':1200}),
                         ('Эффективность переноса 0,1',{'transfer_efficiency':.1}),
                         ('Показатель диффузии 1,75',{'diffusion_exponent':1.75})]:
        r=calculate(replace(p,**changes))
        sensitivity.append({'scenario':name,**{k:r[k] for k in ('L','Dc','epsilon','h_ideal','dP_grid','dP_grid_min','grid_passes')}})
    write_csv('sensitivity',sensitivity)
    pairs=[('W','W','Удаляемая вода, кг/с'),('L','L','Сухой воздух, кг/с'),('V','V','Объёмный расход, м³/с'),
           ('Dc','D_selected','Диаметр, м'),('epsilon','epsilon','Порозность'),
           ('h_ideal','h_calc','Высота переноса*, м'),('dP_grid_min','dP_grid_min','Минимум решётки**, Па'),
           ('dP_grid','dP_grid','Решётка, Па'),('dP_total','dP_total','Слой + решётка, Па')]
    comparison=[dict(quantity=label,legacy=old[ok],research=base[nk],change_pct=100*(base[nk]/old[ok]-1)) for nk,ok,label in pairs]
    write_csv('comparison',comparison)
    lines=['# Результаты вычислительного эксперимента','',
           'Сформированы скриптом build_scientific_report.py. Все результаты — модельные оценки; верификация балансов не заменяет экспериментальную валидацию.',
           '', '## Базовый сценарий','', '| Показатель | Исходный engineering | Research v1 | Изменение, % |','|---|---:|---:|---:|']
    for r in comparison: lines.append(f"| {r['quantity']} | {r['legacy']:.6g} | {r['research']:.6g} | {r['change_pct']:+.2f} |")
    lines+=['','*h_ideal и h_calc имеют разные модельные определения; процентное отличие не является оценкой ошибки.',
            '**Критерий минимального сопротивления сохранён из статьи; его общая применимость независимо не подтверждена.',
            '',f"Уточнённая базовая модель: x*={base['x_star']:.6f}, T*={base['t_star_C']:.3f} °C; Qпот={base['Q_loss_kW']:.3f} кВт. Решётка Fc=3% проходит используемое условие. Предыдущий подбор 51 256 отверстий не переносится на новую модель.",
            '', '## Пять зависимостей','',
            '| График | Начало диапазона (x; y) | Конец диапазона (x; y) |','|---|---|---|']
    for name,x,y,xl,yl,title in specs: lines.append(f'| [{title}]({name}.png) | {x[0]:.6g}; {y[0]:.6g} | {x[-1]:.6g}; {y[-1]:.6g} |')
    lines+=['','Единицы — на осях графиков. В частности h_ideal показана в мм, CSV хранит метры.',
            '', '## Интерпретация','',
            'При фиксированных температурах, влажностях, потерях на единицу испарённой воды и свойствах частиц L пропорционален Gk, а Dc пропорционален √Gk. Это следует непосредственно из балансов; численные прогоны подтверждают масштабирование.',
            'При фиксированных Fc и d0 число отверстий растёт как Dc². Число n в этой зависимости непрерывное расчётное; фактическая раскладка потребует округления и учёта края.',
            'При фиксированных n и d0 Fc убывает как Dc⁻². В графике 3 дополнительно зафиксирован объёмный расход базовой точки. Отмечены только точки, проходящие условия по скорости, порозности, сопротивлению и диапазону Fc=0,02–0,1; это не полный проектный допуск.',
            'График 4 показывает идеализированный внешний перенос. Рост доступной поверхности при уменьшении частиц уменьшает оценку высоты. Малые значения не доказывают, что миллиметрового или более тонкого слоя достаточно для достижения конечной влажности. Рабочая H=0,16 м задаётся отдельно, время пребывания и внутренняя диффузия не рассчитываются.',
            'Во всём диапазоне графика 4 при η=1 выполняется h_ideal<dc. Это выход за физическую интерпретацию сплошного слоя: такую высоту нельзя использовать как расчётную рабочую высоту. Кривая сохранена как диагностический результат ограниченной подмодели. Коэффициент η=0,1 не является обоснованным исправлением этого недостатка.',
            'График 5 линейный по принятому конструктивному правилу, а не вследствие решения кинетической задачи.',
            '', '## Чувствительность','',
            '| Сценарий | Dc, м | ε | h_ideal, мм | ΔPmin, Па | Решётка проходит |','|---|---:|---:|---:|---:|---|']
    for r in sensitivity: lines.append(f"| {r['scenario']} | {r['Dc']:.4f} | {r['epsilon']:.4f} | {r['h_ideal']*1000:.6g} | {r['dP_grid_min']:.2f} | {'да' if r['grid_passes'] else 'нет'} |")
    lines+=['','Изменения параметров — сценарии чувствительности, не доверительные интервалы и не вероятностная оценка погрешности.',
            '', '## Численная проверка','',f'Максимальные абсолютные невязки по {len(allruns)} полным прогонам:','', '```json',json.dumps(audit,indent=2),'```',
            '', 'Единицы: массовые невязки — кг/с; энергетическая — кВт; линии насыщения — кДж/кг сухого воздуха.',
            '', '## Что нужно для проектных выводов','',
            'Измеренная плотность и гранулометрия песка, форма частиц, экспериментальные кривые сушки и равновесная влажность, сведения о времени пребывания, проверка распределения газа и сопротивления решётки. До получения этих данных выводы ограничены исследуемыми расчётными сценариями.']
    (OUT/'RESULTS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    manifest={'python':platform.python_version(),'matplotlib':matplotlib.__version__,
              'model':'research_v1','baseline':base['input'],
              'sha256':{f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in
                        ['dryer_research.py','dryer_calculator.py','build_scientific_report.py','test_dryer_research.py']}}
    (OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'baseline_Dc':base['Dc'],'fixed_n':n_fixed,'audit':audit,
                      'particle_h_mm':[particle_runs[0]['h_ideal']*1000,particle_runs[-1]['h_ideal']*1000],
                      'fixed_grid_pass_count':sum(r['passes_selected_checks'] for r in fixed)},indent=2))

if __name__=='__main__': main()
