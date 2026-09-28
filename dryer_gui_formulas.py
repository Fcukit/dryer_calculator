#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import tkinter as tk
from tkinter import ttk, messagebox

try:
    import matplotlib
    matplotlib.use('TkAgg')
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
    MATPLOTLIB_OK = True
except Exception:
    MATPLOTLIB_OK = False

from dryer_calculator import DryerInput, calculate, ARTICLE_BENCHMARK

FIELDS = [
    ('dry_productivity_kg_s','Производительность, кг/с'),
    ('particle_diameter_mm','Средний диаметр частиц, мм'),
    ('initial_moisture_pct','Начальная влажность, %'),
    ('final_moisture_pct','Конечная влажность, %'),
    ('material_inlet_temp_C','Температура материала на входе, °C'),
    ('particle_density_kg_m3','Плотность частиц, кг/м³'),
    ('material_cp_kJ_kgK','Теплоёмкость материала, кДж/(кг·К)'),
    ('air_before_heater_temp_C','Температура воздуха до калорифера, °C'),
    ('air_before_heater_RH_pct','Относительная влажность воздуха, %'),
    ('air_after_heater_temp_C','Температура воздуха после калорифера, °C'),
    ('air_outlet_temp_C','Температура воздуха на выходе, °C'),
    ('pressure_kPa','Атмосферное давление, кПа'),
    ('fluidization_number','Рабочее число псевдоожижения Kω'),
    ('hole_diameter_m','Диаметр отверстий решётки, м'),
    ('open_area_fraction','Доля живого сечения Fc'),
]

RESULTS = [
    ('W','Удаляемая влага W, кг/с'),('x0','x₀, кг/кг сух. воздуха'),
    ('I0','I₀, кДж/кг сух. воздуха'),('I1','I₁, кДж/кг сух. воздуха'),
    ('x2','x₂, кг/кг сух. воздуха'),('L','Расход сухого воздуха L, кг/с'),
    ('V','Объёмный расход V, м³/с'),('Ar','Критерий Архимеда Ar'),
    ('Re_mf','Re начала псевдоожижения'),('w_mf','Скорость начала псевдоожижения, м/с'),
    ('w_carry','Скорость уноса, м/с'),('w','Рабочая скорость, м/с'),
    ('D_raw','Расчётный диаметр, м'),('epsilon','Порозность ε'),
    ('beta','Коэффициент массоотдачи β, м/с'),('h_calc','Расчётная высота h, м'),
    ('H','Рабочая высота слоя H, м'),('H_sep','Сепарационное пространство, м'),
    ('H_total','Общая высота аппарата, м'),('n_holes','Число отверстий'),
    ('dP_bed','Сопротивление слоя, Па'),('dP_grid','Сопротивление решётки, Па'),
    ('dP_total','Общее сопротивление, Па')
]

def fmt(v):
    if isinstance(v,float):
        if v and (abs(v)<1e-3 or abs(v)>=1e5): return f'{v:.6e}'
        return f'{v:.6g}'
    return str(v)

class DryerGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Расчёт сушилки кипящего слоя')
        self.geometry('1220x820')
        self.minsize(1000,700)

        # На старом системном Tk/Aqua в новых macOS окно иногда становится чёрным.
        style = ttk.Style(self)
        try:
            if 'clam' in style.theme_names():
                style.theme_use('clam')
        except tk.TclError:
            pass

        self.configure(bg='#f2f2f2')
        style.configure('.', background='#f2f2f2', foreground='#111111')
        style.configure('TFrame', background='#f2f2f2')
        style.configure('TLabel', background='#f2f2f2', foreground='#111111')
        style.configure('TNotebook', background='#f2f2f2')
        style.configure('TNotebook.Tab', padding=(10, 5))
        self.defaults = DryerInput()
        self.entries = {}
        self.mode = tk.StringVar(value='engineering')
        self._recalc_job = None
        self._building = True
        self._build()
        self._fill_defaults()
        self._building = False
        self.calculate_now()

    def _build(self):
        top=ttk.Frame(self,padding=8); top.pack(fill='x')
        ttk.Label(top,text='Расчёт по формулам статьи').pack(side='left')
        ttk.Button(top,text='Рассчитать',command=self.calculate_now).pack(side='right',padx=4)
        ttk.Button(top,text='Данные статьи',command=self._fill_defaults).pack(side='right',padx=4)

        self.nb=ttk.Notebook(self); self.nb.pack(fill='both',expand=True,padx=8,pady=(0,8))
        self.t_in=ttk.Frame(self.nb); self.t_res=ttk.Frame(self.nb); self.t_graph=ttk.Frame(self.nb)
        self.nb.add(self.t_in,text='Исходные данные'); self.nb.add(self.t_res,text='Результаты'); self.nb.add(self.t_graph,text='Графики')
        self._input_tab(); self._results_tab(); self._graphs_tab()
        self._graphs_built = False
        self.nb.bind('<<NotebookTabChanged>>', self._on_tab_changed)
        self.status=tk.StringVar(value=''); ttk.Label(self,textvariable=self.status,padding=(8,2)).pack(fill='x')

    def _input_tab(self):
        frame=ttk.Frame(self.t_in,padding=14); frame.pack(fill='both',expand=True)
        for i,(key,label) in enumerate(FIELDS):
            col=0 if i<8 else 2; row=i if i<8 else i-8
            ttk.Label(frame,text=label).grid(row=row,column=col,sticky='w',padx=(0,8),pady=5)
            e=ttk.Entry(frame,width=18)
            e.grid(row=row,column=col+1,sticky='ew',padx=(0,24),pady=5)
            e.bind('<KeyRelease>', self._schedule_recalculate)
            e.bind('<Return>', lambda event: self.calculate_now())
            e.bind('<FocusOut>', self._schedule_recalculate)
            self.entries[key]=e
        frame.columnconfigure(1,weight=1); frame.columnconfigure(3,weight=1)
        ttk.Label(
            frame,
            text=(
                'Расчёт выполняется по формулам, напечатанным в статье. '
                'Опубликованные итоговые числа не используются для подгонки. '
                'Если результат формулы отличается от числа в статье, программа сохраняет результат формулы.'
            ),
            wraplength=1000,
            justify='left'
        ).grid(row=10,column=0,columnspan=4,sticky='w',pady=(18,0))

    def _results_tab(self):
        self.tree=ttk.Treeview(self.t_res,columns=('p','v'),show='headings'); self.tree.heading('p',text='Параметр'); self.tree.heading('v',text='Значение'); self.tree.column('p',width=520); self.tree.column('v',width=220,anchor='e'); self.tree.pack(fill='both',expand=True,padx=10,pady=10)
        self.notes=tk.Text(self.t_res,height=7,wrap='word'); self.notes.pack(fill='x',padx=10,pady=(0,10)); self.notes.config(state='disabled')

    def _graphs_tab(self):
        if not MATPLOTLIB_OK:
            ttk.Label(self.t_graph,text='Для графиков нужен matplotlib.\nУстанови:  python3 -m pip install matplotlib',padding=20,justify='left').pack(anchor='nw'); return
        ttk.Button(self.t_graph,text='Обновить графики',command=self._refresh_graphs).pack(anchor='w',padx=8,pady=8)
        self.gnb=ttk.Notebook(self.t_graph); self.gnb.pack(fill='both',expand=True,padx=8,pady=(0,8))
        self.gtabs={}
        for key,title in [('particle','Размер частиц → скорости'),('prod','Производительность → диаметр'),('moist','Влажность → расход воздуха'),('press','Kω → сопротивление')]:
            tab=ttk.Frame(self.gnb); self.gnb.add(tab,text=title); self.gtabs[key]=tab

    def _fill_defaults(self):
        for key,_ in FIELDS:
            e=self.entries[key]
            e.delete(0,'end')
            e.insert(0,str(getattr(self.defaults,key)))
        if not getattr(self, '_building', False):
            self.calculate_now()

    def _schedule_recalculate(self, event=None):
        if getattr(self, '_building', False):
            return
        if self._recalc_job is not None:
            try:
                self.after_cancel(self._recalc_job)
            except Exception:
                pass
        self._recalc_job = self.after(350, self._live_recalculate)

    def _live_recalculate(self):
        self._recalc_job = None
        try:
            # Пока пользователь набирает число вроде "1." или очищает поле,
            # не показываем всплывающую ошибку на каждый символ.
            self._read_input()
        except Exception:
            self.status.set('Измени данные и закончи ввод числа…')
            return
        self.calculate_now(show_error=False)

    def _read_input(self):
        vals={}
        labels=dict(FIELDS)
        for key,_ in FIELDS:
            s=self.entries[key].get().strip().replace(',','.')
            try: vals[key]=float(s)
            except ValueError: raise ValueError(f'Некорректное число в поле «{labels[key]}»: {s}')
        return DryerInput(**vals)

    def calculate_now(self, show_error=True):
        try:
            inp=self._read_input(); r=calculate(inp,mode='engineering'); self.result=r
            for i in self.tree.get_children(): self.tree.delete(i)
            for key,label in RESULTS:
                if key in r: self.tree.insert('', 'end', values=(label,fmt(r[key])))
            self.notes.config(state='normal'); self.notes.delete('1.0','end')
            for i,w in enumerate(r.get('warnings',[]),1): self.notes.insert('end',f'{i}. {w}\n\n')
            self.notes.config(state='disabled')

            # Любое изменение исходных данных делает графики устаревшими.
            self._graphs_built = False

            # Если пользователь уже находится на вкладке графиков —
            # перестраиваем их сразу.
            if MATPLOTLIB_OK and hasattr(self, 'gnb'):
                try:
                    current = self.nb.nametowidget(self.nb.select())
                    if current is self.t_graph:
                        self.update_idletasks()
                        self.update_graphs()
                        self._graphs_built = True
                except Exception:
                    pass

            self.status.set('Расчёт обновлён по формулам статьи')
        except Exception as e:
            self.status.set('Ошибка расчёта')
            if show_error:
                messagebox.showerror('Ошибка',str(e))

    def _on_tab_changed(self, event=None):
        if not MATPLOTLIB_OK:
            return
        try:
            current = self.nb.nametowidget(self.nb.select())
            if current is self.t_graph and not self._graphs_built:
                self.update_idletasks()
                self.update_graphs()
                self._graphs_built = True
        except Exception as e:
            self.status.set(f'Не удалось построить графики: {e}')

    def _refresh_graphs(self):
        self.update_graphs()
        self._graphs_built = True

    def _embed(self,key,fig):
        tab=self.gtabs[key]
        for ch in tab.winfo_children(): ch.destroy()
        canvas=FigureCanvasTkAgg(fig,master=tab); canvas.draw(); NavigationToolbar2Tk(canvas,tab).update(); canvas.get_tk_widget().pack(fill='both',expand=True)

    def update_graphs(self):
        if not MATPLOTLIB_OK: return
        try: inp=self._read_input()
        except Exception: return
        self._g_particle(inp); self._g_prod(inp); self._g_moist(inp); self._g_press(inp)

    def _g_particle(self,inp):
        ds=[0.2+i*2.8/40 for i in range(41)]; a=[]; b=[]
        for d in ds:
            t=DryerInput(**{**inp.__dict__,'particle_diameter_mm':d}); r=calculate(t,'engineering'); a.append(r['w_mf']); b.append(r['w_carry'])
        fig=Figure(figsize=(8,5),dpi=100); ax=fig.add_subplot(111); ax.plot(ds,a,label='Начало псевдоожижения'); ax.plot(ds,b,label='Скорость уноса'); ax.set_title('Рабочий диапазон скоростей'); ax.set_xlabel('Диаметр частиц, мм'); ax.set_ylabel('Скорость, м/с'); ax.grid(True,alpha=.25); ax.legend(); fig.tight_layout(); self._embed('particle',fig)

    def _g_prod(self,inp):
        g0=max(inp.dry_productivity_kg_s,.05); xs=[g0*(.35+i*1.65/40) for i in range(41)]; ys=[]
        for g in xs:
            t=DryerInput(**{**inp.__dict__,'dry_productivity_kg_s':g}); ys.append(calculate(t,'engineering')['D_raw'])
        fig=Figure(figsize=(8,5),dpi=100); ax=fig.add_subplot(111); ax.plot(xs,ys); ax.set_title('Диаметр сушилки от производительности'); ax.set_xlabel('Производительность, кг/с'); ax.set_ylabel('Диаметр, м'); ax.grid(True,alpha=.25); fig.tight_layout(); self._embed('prod',fig)

    def _g_moist(self,inp):
        lo=max(inp.final_moisture_pct+.5,1); hi=min(35,max(inp.initial_moisture_pct*1.5,lo+5)); xs=[lo+i*(hi-lo)/40 for i in range(41)]; ys=[]
        for w0 in xs:
            try:
                t=DryerInput(**{**inp.__dict__,'initial_moisture_pct':w0}); ys.append(calculate(t,'engineering')['L'])
            except Exception: ys.append(float('nan'))
        fig=Figure(figsize=(8,5),dpi=100); ax=fig.add_subplot(111); ax.plot(xs,ys); ax.set_title('Расход воздуха от начальной влажности'); ax.set_xlabel('Начальная влажность, %'); ax.set_ylabel('Расход сухого воздуха, кг/с'); ax.grid(True,alpha=.25); fig.tight_layout(); self._embed('moist',fig)

    def _g_press(self,inp):
        xs=[1.2+i*2.3/40 for i in range(41)]; ys=[]
        for k in xs:
            try:
                t=DryerInput(**{**inp.__dict__,'fluidization_number':k}); ys.append(calculate(t,'engineering')['dP_total'])
            except Exception: ys.append(float('nan'))
        fig=Figure(figsize=(8,5),dpi=100); ax=fig.add_subplot(111); ax.plot(xs,ys); ax.set_title('Гидравлическое сопротивление от Kω'); ax.set_xlabel('Рабочее число псевдоожижения Kω'); ax.set_ylabel('Общее сопротивление, Па'); ax.grid(True,alpha=.25); fig.tight_layout(); self._embed('press',fig)


if __name__=='__main__':
    DryerGUI().mainloop()
