"""Tema gelap dan komponen visual bersama untuk antarmuka jendela (tkinter murni)."""
from __future__ import annotations

import math
import tkinter as tk
from collections import deque
from tkinter import ttk
from tkinter import font as tkfont

# ------------------------------------------------------------------ palet
BG = "#0a1120"
PANEL = "#0f1830"
CARD = "#15213b"
CARD2 = "#1b2a4a"
BORDER = "#263553"
TEXT = "#e8eefb"
MUTED = "#8fa1c0"
SUBTLE = "#5d6f90"
TEAL = "#2dd4bf"
GREEN = "#34d399"
ORANGE = "#fb923c"
BLUE = "#60a5fa"
RED = "#f87171"
AMBER = "#fbbf24"
PURPLE = "#a78bfa"
PINK = "#f472b6"

SCEN_COLORS = {"S1": ORANGE, "S2": GREEN, "S3": PURPLE, "S4": PINK}

FONT_UI = "Segoe UI"
FONT_MONO = "Consolas"


def pick_fonts(root) -> None:
    """Pilih font yang tersedia (Segoe UI/Consolas di Windows; cadangan di sistem lain)."""
    global FONT_UI, FONT_MONO
    fams = set(tkfont.families(root))
    for f in ("Segoe UI", "Helvetica Neue", "Inter", "Ubuntu", "DejaVu Sans", "Arial"):
        if f in fams:
            FONT_UI = f
            break
    for f in ("Consolas", "Menlo", "DejaVu Sans Mono", "Courier New"):
        if f in fams:
            FONT_MONO = f
            break


def F(size=10, weight="normal"):
    return (FONT_UI, size, weight)


def M(size=9):
    return (FONT_MONO, size)


def _rgb(h):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def mix(c1, c2, t):
    t = max(0.0, min(1.0, float(t)))
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def fmt(x, nd=1):
    """Angka berformat Indonesia (titik ribuan, koma desimal)."""
    try:
        return f"{float(x):,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return str(x)


# ------------------------------------------------------------------ gaya ttk
def apply_styles(root) -> None:
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure(".", background=BG, foreground=TEXT, fieldbackground=CARD, bordercolor=BORDER, lightcolor=BORDER,
                 darkcolor=BORDER, troughcolor=PANEL, font=F(10))
    st.configure("TFrame", background=BG)
    st.configure("TLabel", background=BG, foreground=TEXT)
    st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
    st.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(16, 9), borderwidth=0, font=F(10, "bold"))
    st.map("TNotebook.Tab", background=[("selected", CARD2), ("active", CARD)], foreground=[("selected", TEAL), ("active", TEXT)])
    st.configure("Sub.TNotebook", background=BG, borderwidth=0)
    st.configure("Sub.TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(11, 6), font=F(9, "bold"))
    st.map("Sub.TNotebook.Tab", background=[("selected", CARD2), ("active", CARD)], foreground=[("selected", BLUE), ("active", TEXT)])
    st.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT, rowheight=24, borderwidth=0, font=F(9))
    st.configure("Treeview.Heading", background=CARD2, foreground=TEAL, relief="flat", font=F(9, "bold"), padding=(6, 5))
    st.map("Treeview", background=[("selected", "#27426f")], foreground=[("selected", "#ffffff")])
    st.map("Treeview.Heading", background=[("active", BORDER)])
    st.configure("TCombobox", fieldbackground=CARD2, background=CARD2, foreground=TEXT, arrowcolor=TEAL, bordercolor=BORDER,
                 selectbackground=CARD2, selectforeground=TEXT)
    st.map("TCombobox", fieldbackground=[("readonly", CARD2)], foreground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", CARD2)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", "#27426f")
    st.configure("Horizontal.TProgressbar", background=TEAL, troughcolor=PANEL, bordercolor=BORDER, lightcolor=TEAL, darkcolor=TEAL, thickness=8)
    st.configure("Vertical.TScrollbar", background=CARD2, troughcolor=PANEL, bordercolor=PANEL, arrowcolor=MUTED, gripcount=0)
    st.configure("Horizontal.TScrollbar", background=CARD2, troughcolor=PANEL, bordercolor=PANEL, arrowcolor=MUTED)
    st.configure("Horizontal.TScale", background=BG, troughcolor=BORDER, sliderthickness=14)
    st.configure("TCheckbutton", background=PANEL, foreground=TEXT)
    st.map("TCheckbutton", background=[("active", PANEL)])


# ------------------------------------------------------------------ widget dasar
class FlatButton(tk.Label):
    """Tombol datar bertema dengan efek hover; dapat dinonaktifkan."""

    def __init__(self, parent, text, command, bg=CARD2, fg=TEXT, hover=None, accent=False, font=None, padx=14, pady=7):
        self._bg = TEAL if accent else bg
        self._fg = "#04211d" if accent else fg
        self._hover = hover or (mix(self._bg, "#ffffff", 0.14))
        super().__init__(parent, text=text, bg=self._bg, fg=self._fg, font=font or F(10, "bold"), padx=padx, pady=pady, cursor="hand2")
        self._cmd = command
        self._enabled = True
        self.bind("<Enter>", lambda e: self._on_enter())
        self.bind("<Leave>", lambda e: self._on_leave())
        self.bind("<Button-1>", lambda e: self._click())

    def _on_enter(self):
        if self._enabled:
            self.configure(bg=self._hover)

    def _on_leave(self):
        self.configure(bg=self._bg if self._enabled else mix(self._bg, BG, 0.55))

    def _click(self):
        if self._enabled and self._cmd:
            self._cmd()

    def set_enabled(self, flag: bool):
        self._enabled = flag
        self.configure(bg=self._bg if flag else mix(self._bg, BG, 0.55), fg=self._fg if flag else SUBTLE,
                       cursor="hand2" if flag else "arrow")

    def set_text(self, text):
        self.configure(text=text)

    def set_colors(self, bg, fg=None):
        self._bg = bg
        self._hover = mix(bg, "#ffffff", 0.14)
        if fg:
            self._fg = fg
        self.configure(bg=bg, fg=self._fg)


class Card(tk.Frame):
    """Kartu bersudut tegas dengan judul kecil dan garis aksen di atas."""

    def __init__(self, parent, title=None, accent=TEAL, bg=CARD, pad=12):
        super().__init__(parent, bg=bg, highlightbackground=BORDER, highlightthickness=1)
        tk.Frame(self, bg=accent, height=2).pack(fill="x", side="top")
        self.body = tk.Frame(self, bg=bg)
        if title:
            tk.Label(self, text=title.upper(), bg=bg, fg=MUTED, font=F(8, "bold"), anchor="w").pack(fill="x", padx=pad, pady=(8, 0))
        self.body.pack(fill="both", expand=True, padx=pad, pady=(4, pad))


class KPI(tk.Frame):
    """Kartu angka besar (judul, nilai, satuan, keterangan)."""

    def __init__(self, parent, title, unit="", color=TEAL, note=""):
        super().__init__(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        tk.Frame(self, bg=color, height=2).pack(fill="x")
        tk.Label(self, text=title.upper(), bg=CARD, fg=MUTED, font=F(8, "bold"), anchor="w").pack(fill="x", padx=12, pady=(8, 0))
        row = tk.Frame(self, bg=CARD)
        row.pack(fill="x", padx=12)
        self.value = tk.Label(row, text="-", bg=CARD, fg=TEXT, font=F(24, "bold"))
        self.value.pack(side="left")
        self.unit = tk.Label(row, text=unit, bg=CARD, fg=color, font=F(11, "bold"))
        self.unit.pack(side="left", padx=(6, 0), pady=(10, 0))
        self.note = tk.Label(self, text=note, bg=CARD, fg=SUBTLE, font=F(8), anchor="w", justify="left", wraplength=210)
        self.note.pack(fill="x", padx=12, pady=(0, 9))

    def set(self, value, note=None):
        self.value.configure(text=value)
        if note is not None:
            self.note.configure(text=note)


class Chip(tk.Label):
    """Label berbentuk pil untuk status."""

    def __init__(self, parent, text="", color=TEAL):
        super().__init__(parent, text=text, bg=mix(color, BG, 0.78), fg=color, font=F(9, "bold"), padx=10, pady=3)

    def set(self, text, color):
        self.configure(text=text, bg=mix(color, BG, 0.78), fg=color)


class ArcGauge(tk.Canvas):
    """Gauge busur setengah lingkaran dengan tanda ambang (cut-in, rated, cut-out)."""

    def __init__(self, parent, title, unit, vmax, color=TEAL, marks=None, size=(210, 140), decimals=1):
        w, h = size
        super().__init__(parent, width=w, height=h, bg=CARD, highlightthickness=0)
        self.w, self.h = w, h
        self.vmax, self.color, self.unit, self.decimals = vmax, color, unit, decimals
        cx, cy, r = w / 2, h - 24, min(w / 2 - 28, h - 46)
        self.geom = (cx, cy, r)
        self.create_arc(cx - r, cy - r, cx + r, cy + r, start=0, extent=180, style="arc", outline=BORDER, width=12)
        self.arc = self.create_arc(cx - r, cy - r, cx + r, cy + r, start=180, extent=0, style="arc", outline=color, width=12)
        for mv, label in (marks or []):
            a = math.pi * (1 - mv / vmax)
            x1, y1 = cx + (r - 9) * math.cos(a), cy - (r - 9) * math.sin(a)
            x2, y2 = cx + (r + 9) * math.cos(a), cy - (r + 9) * math.sin(a)
            self.create_line(x1, y1, x2, y2, fill=MUTED, width=2)
            self.create_text(cx + (r + 17) * math.cos(a), cy - (r + 17) * math.sin(a), text=label, fill=SUBTLE, font=F(7))
        self.txt = self.create_text(cx, cy - r * 0.38, text="0", fill=TEXT, font=F(20, "bold"))
        self.create_text(cx, cy - r * 0.38 + 22, text=unit, fill=MUTED, font=F(9))
        self.create_text(cx, h - 8, text=title.upper(), fill=MUTED, font=F(8, "bold"))

    def set(self, value, color=None):
        v = max(0.0, min(float(value), self.vmax))
        self.itemconfigure(self.arc, extent=-180.0 * v / self.vmax + 1e-6)
        if color:
            self.itemconfigure(self.arc, outline=color)
        self.itemconfigure(self.txt, text=fmt(value, self.decimals))


class LineGraph(tk.Frame):
    """Grafik operasional Matplotlib yang diperbarui dari data simulasi (bukan PNG)."""

    def __init__(self, parent, title, unit, series, height=170, fixed_range=None, decimals=1, hline=None, band=None, hlines=None, x_range=None):
        super().__init__(parent, bg=CARD, height=height)
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

        self.title, self.unit, self.series = title, unit, series
        self.fixed_range, self.decimals, self.hline, self.band = fixed_range, decimals, hline, band
        self.hlines = hlines or []
        self.x_range = x_range
        self.data = {spec[0]: ([], []) for spec in series}
        self.visible = {spec[0]: True for spec in series}
        self.vlines, self.points = [], []
        dpi = 100
        fig_h = max(1.35, height / dpi)
        self.fig = Figure(figsize=(7.2, fig_h), dpi=dpi, facecolor=CARD)
        self.ax = self.fig.add_subplot(111)
        self.fig.subplots_adjust(left=0.095, right=0.985, top=0.78, bottom=0.25)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.canvas.get_tk_widget().configure(highlightthickness=0, bg=CARD)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self._style_axes()
        self.redraw()

    def _style_axes(self):
        self.ax.set_facecolor(CARD)
        self.ax.tick_params(colors=SUBTLE, labelsize=7)
        for spine in self.ax.spines.values():
            spine.set_color(BORDER)
        self.ax.grid(True, color=BORDER, linewidth=0.65, alpha=0.8)

    def set_data(self, name, xs, ys):
        # Data baru disimpan; redraw() dipanggil sekali setelah semua seri diperbarui.
        self.data[name] = (list(xs), list(ys))

    def set_visible(self, name, flag):
        self.visible[name] = flag

    def redraw(self):
        self.ax.clear()
        self._style_axes()
        self.ax.set_title(self.title, color=MUTED, fontsize=8, fontweight="bold", loc="left", pad=5)
        if self.unit:
            self.ax.set_ylabel(self.unit, color=SUBTLE, fontsize=7)
        xs_all = [x for name, (xs, _) in self.data.items() if self.visible.get(name) and len(xs) for x in (xs[0], xs[-1])]
        if self.x_range:
            x0, x1 = self.x_range
        elif xs_all:
            x0, x1 = min(xs_all), max(xs_all)
        else:
            x0, x1 = 0.0, 1.0
        if x1 - x0 < 1e-9:
            x1 = x0 + 1.0
        ys_all = [y for name, (_, ys) in self.data.items() if self.visible.get(name) for y in ys]
        if self.fixed_range:
            y0, y1 = self.fixed_range
        else:
            refs = [self.hline] + [item[0] for item in self.hlines]
            vals = ys_all + [v for v in refs if v is not None]
            y0, y1 = (min(vals), max(vals)) if vals else (0.0, 1.0)
            if y1 - y0 < 1e-9:
                y1 = y0 + 1.0
            pad = 0.08 * (y1 - y0)
            y0, y1 = y0 - pad, y1 + pad
        self.ax.set_xlim(x0, x1)
        self.ax.set_ylim(y0, y1)
        if self.band:
            self.ax.axhspan(self.band[0], self.band[1], color=GREEN, alpha=0.10, zorder=0)
        if self.hline is not None:
            self.ax.axhline(self.hline, color=SUBTLE, linestyle="--", linewidth=0.8)
        for val, col, lab in self.hlines:
            self.ax.axhline(val, color=col, linestyle="--", linewidth=0.8, label=lab or None)
        for vx, col, lab in self.vlines:
            self.ax.axvline(vx, color=col, linestyle="--", linewidth=1.0, label=lab or None)
        for spec in self.series:
            name, color = spec[0], spec[1]
            if not self.visible.get(name):
                continue
            xs, ys = self.data.get(name, ([], []))
            if len(xs) >= 1 and len(xs) == len(ys):
                self.ax.plot(xs, ys, color=color, linewidth=1.65, label=name)
                if len(spec) > 2 and spec[2] == "area":
                    self.ax.fill_between(xs, ys, 0, color=color, alpha=0.15)
        for x, y, col, lab in self.points:
            self.ax.scatter([x], [y], color=col, s=18, zorder=5, label=lab or None)
        handles, labels = self.ax.get_legend_handles_labels()
        if labels:
            # Hanya nama seri; label garis acuan tidak mendominasi legenda.
            self.ax.legend(loc="upper left", bbox_to_anchor=(0, 1.02), ncol=min(4, max(1, len(labels))),
                           fontsize=6.5, frameon=False, labelcolor=TEXT, handlelength=1.4)
        self.ax.xaxis.label.set_color(SUBTLE)
        self.ax.tick_params(axis="x", labelsize=7)
        self.canvas.draw_idle()


class BarGraph(tk.Canvas):
    """Grafik batang sederhana (mis. energi bulanan yang terisi seiring waktu berjalan)."""

    def __init__(self, parent, title, unit, labels, color=GREEN, height=150, decimals=0):
        super().__init__(parent, height=height, bg=CARD, highlightthickness=0)
        self.title, self.unit, self.labels, self.color, self.decimals = title, unit, labels, color, decimals
        self.values = [0.0] * len(labels)
        self.highlight = -1
        self.vmax = None
        self.note = ""
        self.bind("<Configure>", lambda e: self.redraw())

    def set_values(self, values, highlight=-1, vmax=None, note=""):
        self.values, self.highlight, self.vmax, self.note = list(values), highlight, vmax, note

    def redraw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 200), max(self.winfo_height(), 100)
        l, r, t, b = 50, 12, 26, 22
        pw, ph = w - l - r, h - t - b
        vmax = self.vmax or max(max(self.values), 1.0)
        self.create_text(l, 10, text=self.title.upper(), anchor="w", fill=MUTED, font=F(8, "bold"))
        self.create_text(w - r, 10, text=(self.note + "   " if self.note else "") + self.unit, anchor="e", fill=SUBTLE, font=F(8))
        for i in range(5):
            gy = t + ph * i / 4
            self.create_line(l, gy, w - r, gy, fill=BORDER)
            self.create_text(l - 6, gy, text=fmt(vmax * (1 - i / 4), self.decimals), anchor="e", fill=SUBTLE, font=F(8))
        n = len(self.values)
        bw = pw / n
        for i, v in enumerate(self.values):
            x0 = l + i * bw + bw * 0.16
            x1 = l + (i + 1) * bw - bw * 0.16
            y1 = t + ph
            y0 = y1 - ph * min(v / vmax, 1.0)
            col = AMBER if i == self.highlight else self.color
            if v > 0:
                self.create_rectangle(x0, y0, x1, y1, fill=col, outline="")
            else:
                self.create_rectangle(x0, y1 - 2, x1, y1, fill=BORDER, outline="")
            self.create_text((x0 + x1) / 2, h - 10, text=self.labels[i], fill=TEXT if i == self.highlight else SUBTLE, font=F(8))


class FreqMeter(tk.Canvas):
    """Meter frekuensi horizontal (49-51 Hz) dengan jarum untuk tiap pengendali dan zona hijau +/- pita settling."""

    def __init__(self, parent, controllers, f0=50.0, span=1.0, band=0.05, height=74):
        super().__init__(parent, height=height, bg=CARD, highlightthickness=0)
        self.controllers, self.f0, self.span, self.band = controllers, f0, span, band
        self.values = {n: f0 for n, _ in controllers}
        self.bind("<Configure>", lambda e: self.redraw())

    def set(self, values):
        self.values = dict(values)

    def redraw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), 200), max(self.winfo_height(), 60)
        l, r = 28, 28
        y = h * 0.52
        pw = w - l - r

        def px(f): return l + (f - (self.f0 - self.span)) / (2 * self.span) * pw
        self.create_rectangle(l, y - 7, w - r, y + 7, fill=PANEL, outline=BORDER)
        self.create_rectangle(px(self.f0 - 0.5), y - 7, px(self.f0 + 0.5), y + 7, fill=mix(AMBER, PANEL, 0.82), outline="")
        self.create_rectangle(px(self.f0 - self.band), y - 7, px(self.f0 + self.band), y + 7, fill=mix(GREEN, PANEL, 0.55), outline="")
        for k in range(-4, 5):
            f = self.f0 + k * self.span / 4
            self.create_line(px(f), y + 9, px(f), y + 14, fill=SUBTLE)
            self.create_text(px(f), y + 24, text=fmt(f, 2 if abs(self.span) < 2 else 1), fill=SUBTLE, font=F(8))
        for i, (name, col) in enumerate(self.controllers):
            f = min(max(self.values.get(name, self.f0), self.f0 - self.span), self.f0 + self.span)
            x = px(f)
            yy = y - 9 - i * 0
            self.create_polygon(x - 6, y - 20 + (i % 2) * 2, x + 6, y - 20 + (i % 2) * 2, x, y - 8, fill=col, outline="")
        self.create_text(l, 9, text="FREKUENSI (Hz)", anchor="w", fill=MUTED, font=F(8, "bold"))


class ScrollFrame(tk.Frame):
    """Frame yang bisa digulir (untuk panel parameter)."""

    def __init__(self, parent, bg=PANEL, width=300):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, width=width)
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.sb.pack(side="right", fill="y")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.bind("<Enter>", lambda e: self._bind_wheel(True))
        self.canvas.bind("<Leave>", lambda e: self._bind_wheel(False))

    def _bind_wheel(self, on):
        if on:
            self.canvas.bind_all("<MouseWheel>", self._wheel)
        else:
            self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, e):
        self.canvas.yview_scroll(int(-e.delta / 120), "units")


class DataTable(tk.Frame):
    """Tabel Treeview bertema dengan scrollbar dari DataFrame pandas."""

    def __init__(self, parent, height=10):
        super().__init__(parent, bg=BG)
        self.tree = ttk.Treeview(self, show="headings", height=height)
        vs = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        hs = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.tree.tag_configure("odd", background=mix(CARD, BG, 0.25))
        self.tree.tag_configure("even", background=CARD)

    def show(self, df, nd=2):
        self.tree.delete(*self.tree.get_children())
        cols = [str(c) for c in df.columns]
        self.tree.configure(columns=cols)
        for c in cols:
            self.tree.heading(c, text=c.replace("_", " "))
            self.tree.column(c, width=max(90, min(240, 8 * len(c) + 18)), anchor="center", stretch=False)
        for i, row in enumerate(df.itertuples(index=False)):
            vals = []
            for v in row:
                if isinstance(v, float):
                    vals.append("-" if v != v else fmt(v, nd))
                elif isinstance(v, bool):
                    vals.append("Ya" if v else "Tidak")
                else:
                    vals.append(str(v))
            self.tree.insert("", "end", values=vals, tags=("odd" if i % 2 else "even",))
