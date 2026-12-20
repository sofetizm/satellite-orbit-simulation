from bisect import bisect_right
from math import ceil, floor, log10
from time import perf_counter
import tkinter as tk
from tkinter import messagebox, ttk

from orbit import Simulation, Vector

BG = '#e9e9eb'
PLOT = '#fcfcfd'
GRID = '#e8e9ed'
MUTED = '#626977'
NOMINAL = '#777f8c'
ACTUAL = '#264e83'
PREVIEW = '#b7c8e0'
EVENT = '#985225'
FUTURE = '#a77f68'


def number(value, digits=2):
    return f'{value:.{digits}f}'.replace('.', ',')


class OrbitPlot(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, bg=PLOT, highlightthickness=1,
                         highlightbackground='#bcbec5', width=640, height=426)
        self.simulation = None
        self.phase = 0.0
        self.bind('<Configure>', self.redraw)

    def set_simulation(self, simulation):
        self.simulation = simulation
        self.data = simulation.samples()
        self.phases = tuple(sample[0] for sample in self.data)
        self.phase = 0.0
        self.redraw()

    def screen(self, vector):
        return self.center_x + vector.x * self.scale, self.center_y - vector.y * self.scale

    def redraw(self, event=None):
        if self.simulation is None:
            return
        self.delete('all')
        width, height = max(self.winfo_width(), 2), max(self.winfo_height(), 2)
        if width < 100 or height < 100:
            return
        vectors = [p for _, ideal, actual in self.data for p in (ideal, actual)]
        left, right = min(v.x for v in vectors), max(v.x for v in vectors)
        bottom, top = min(v.y for v in vectors), max(v.y for v in vectors)
        self.scale = min((width - 72) / (right - left), (height - 72) / (top - bottom))
        self.center_x = width / 2 - (left + right) * self.scale / 2
        self.center_y = height / 2 + (top + bottom) * self.scale / 2

        self.draw_axes(width, height)
        self.draw_path((sample[1] for sample in self.data), fill=NOMINAL, width=1.6, dash=(5, 5))
        self.draw_path((sample[2] for sample in self.data), fill=PREVIEW, width=2)
        x, y = self.screen(self.simulation.focus)
        self.create_oval(x-3, y-3, x+3, y+3, fill=MUTED, outline='')
        self.create_text(x+9, y-10, text='F', fill=MUTED, anchor='w')
        x, y = self.screen(self.simulation.initial)
        self.create_oval(x-4, y-4, x+4, y+4, outline=ACTUAL, width=1.3, fill=PLOT)
        self.create_text(x+9, y+9, text='a₀', fill=ACTUAL, anchor='w')
        self.draw_current()

    def draw_axes(self, width, height):
        rough = 55 / self.scale
        magnitude = 10 ** floor(log10(rough))
        step = next(magnitude * multiple for multiple in (1, 2, 5, 10)
                    if magnitude * multiple >= rough)
        for horizontal in (True, False):
            center = self.center_x if horizontal else self.center_y
            extent = width if horizontal else height
            for index in range(ceil(-center / (self.scale * step)),
                               floor((extent - center) / (self.scale * step)) + 1):
                position = center + index * self.scale * step
                color = '#b7bec8' if index == 0 else GRID
                if horizontal:
                    self.create_line(position, 0, position, height, fill=color)
                else:
                    self.create_line(0, position, width, position, fill=color)
        self.create_text(width-12, self.center_y-10, text='x', fill=MUTED)
        self.create_text(self.center_x+10, 12, text='y', fill=MUTED)

    def draw_path(self, points, **style):
        coords = [coordinate for point in points for coordinate in self.screen(point)]
        if len(coords) >= 4:
            self.create_line(*coords, **style)

    def set_phase(self, phase):
        self.phase = phase
        if self.winfo_width() >= 100 and self.winfo_height() >= 100 and hasattr(self, 'scale'):
            self.draw_current()

    def draw_current(self):
        self.delete('current')
        current = self.simulation.state_at(self.phase).position
        end = bisect_right(self.phases, self.phase)
        traveled = [point for _, _, point in self.data[:end]]
        traveled.append(current)
        self.draw_path(traveled, fill=ACTUAL, width=2.4, tags='current')
        for index, event in enumerate(self.simulation.events, 1):
            x, y = self.screen(event.position)
            direction = event.delta * (1 / event.delta.length)
            endpoint = x + direction.x * 26, y - direction.y * 26
            color = EVENT if self.phase >= event.phase else FUTURE
            self.create_line(x, y, *endpoint, fill=color, width=1.8, arrow=tk.LAST,
                             arrowshape=(7, 9, 3), tags='current')
            self.create_oval(x-3, y-3, x+3, y+3, fill=color, outline='', tags='current')
            self.create_text(endpoint[0] + direction.x * 9, endpoint[1] - direction.y * 9,
                             text=str(index), fill=color, tags='current')
        x, y = self.screen(current)
        self.create_oval(x-6, y-6, x+6, y+6, fill=ACTUAL, outline='white', width=1.4, tags='current')


class SatelliteApp:
    def __init__(self, root):
        self.root = root
        self.animation = None
        self.phase = 0.0
        self.updating_slider = False
        root.title('Движение спутника')
        root.configure(bg=BG)
        root.minsize(890, 570)
        style = ttk.Style(root)
        style.configure('TFrame', background=BG)
        style.configure('TLabel', background=BG, foreground='#242a34')
        style.configure('Legend.TLabel', background=BG, foreground=MUTED)

        frame = ttk.Frame(root, padding=16)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        controls = ttk.Frame(frame)
        controls.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 12))
        self.fields = []
        for i, (caption, initial) in enumerate((('Полуось a', '8'), ('Полуось b', '5'), ('Период T, с', '12'))):
            ttk.Label(controls, text=caption).grid(row=0, column=2*i, padx=(0, 6), sticky='w')
            field = ttk.Entry(controls, width=7)
            field.grid(row=0, column=2*i+1, padx=(0, 15))
            field.insert(0, initial)
            self.fields.append(field)
        ttk.Button(controls, text='Построить', command=self.rebuild).grid(row=0, column=6)

        self.plot = OrbitPlot(frame)
        self.plot.grid(row=1, column=0, sticky='nsew')
        side = ttk.Frame(frame)
        side.grid(row=1, column=1, padx=(14, 0), sticky='new')
        ttk.Label(side, text='Возмущения').pack(anchor='w', pady=(0, 8))
        self.events = ttk.Treeview(side, columns=('number', 'time', 'angle'), show='headings', height=5,
                                   selectmode='none')
        for key, title, size in (('number', '№', 34), ('time', 'Время, с', 79), ('angle', 'Направление', 99)):
            self.events.heading(key, text=title)
            self.events.column(key, width=size, minwidth=size, stretch=False, anchor='center')
        self.events.tag_configure('done', foreground=EVENT)
        self.events.pack(anchor='w')
        ttk.Label(side, text='Угол от оси x против\nчасовой стрелки', style='Legend.TLabel').pack(anchor='w', pady=(9, 0))
        ttk.Label(side, text='Исходная орбита — пунктир\nПосле толчков — синяя линия',
                  style='Legend.TLabel').pack(anchor='w', pady=(18, 0))

        timeline = ttk.Frame(frame)
        timeline.grid(row=2, column=0, columnspan=2, pady=(12, 0), sticky='ew')
        timeline.columnconfigure(2, weight=1)
        self.play = ttk.Button(timeline, text='Запустить', width=10, command=self.toggle)
        self.play.grid(row=0, column=0, padx=(0, 7))
        ttk.Button(timeline, text='Сначала', command=self.reset).grid(row=0, column=1, padx=(0, 12))
        self.slider = ttk.Scale(timeline, from_=0, to=1, orient='horizontal', command=self.seek)
        self.slider.grid(row=0, column=2, sticky='ew')
        self.clock = tk.StringVar()
        ttk.Label(timeline, textvariable=self.clock, width=24, anchor='e').grid(row=0, column=3, padx=(10, 0))
        self.rebuild()

    def rebuild(self):
        try:
            values = [float(field.get().strip().replace(',', '.')) for field in self.fields]
            scenario = Simulation(*values)
        except ValueError as error:
            message = str(error) if 'долж' in str(error) else 'Введите числа для полуосей и периода.'
            messagebox.showwarning('Параметры орбиты', message, parent=self.root)
            return
        self.stop()
        self.simulation = scenario
        self.events.delete(*self.events.get_children())
        for i, impulse in enumerate(scenario.events, 1):
            self.events.insert('', 'end', iid=str(i),
                               values=(i, number(impulse.phase * scenario.period), f'{impulse.angle}°'))
        self.plot.set_simulation(scenario)
        self.set_phase(0.0)

    def set_phase(self, phase):
        self.phase = phase
        self.updating_slider = True
        self.slider.set(phase)
        self.updating_slider = False
        self.plot.set_phase(phase)
        self.clock.set(f't = {number(phase * self.simulation.period)} из {number(self.simulation.period)} с')
        for i, event in enumerate(self.simulation.events, 1):
            self.events.item(str(i), tags=('done',) if event.phase <= phase else ())

    def stop(self):
        if self.animation is not None:
            self.root.after_cancel(self.animation)
            self.animation = None
        self.play.configure(text='Продолжить' if 0 < self.phase < 1 else 'Запустить')

    def reset(self):
        self.set_phase(0.0)
        self.stop()

    def seek(self, value):
        if not self.updating_slider and hasattr(self, 'simulation'):
            self.set_phase(float(value))
            self.stop()

    def toggle(self):
        if self.animation is not None:
            self.stop()
            return
        if self.phase >= 1:
            self.set_phase(0.0)
        self.anchor = perf_counter()
        self.start_phase = self.phase
        self.play.configure(text='Пауза')
        self.animate()

    def animate(self):
        self.animation = None
        elapsed = (perf_counter() - self.anchor) / self.simulation.period
        self.set_phase(min(1.0, self.start_phase + elapsed))
        if self.phase < 1:
            self.animation = self.root.after(25, self.animate)
        else:
            self.play.configure(text='Запустить')


def main():
    root = tk.Tk()
    SatelliteApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
