"""tkinter PALSU untuk menguji kode antarmuka tanpa layar. Hanya menangkap galat Python (salah nama, argumen, logika);
tampilan visual tidak dapat diuji dengan cara ini."""
import itertools, sys, types
from matplotlib.backends.backend_agg import FigureCanvasAgg

_ids = itertools.count(1)
_registry = {}
calls = {"showinfo": [], "showerror": [], "askyesno": []}


class _Base:
    def __init__(self, master=None, cnf=None, **kw):
        self.master = master
        self._cfg = dict(kw)
        self._binds = {}
        self._children = []
        self._name = f".w{next(_ids)}"
        _registry[self._name] = self
        if master is not None and hasattr(master, "_children"):
            master._children.append(self)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if name.startswith("create_"):
            return lambda *a, **k: next(_ids)
        return lambda *a, **k: None

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            self._cfg.update(cnf)
        self._cfg.update(kw)
    config = configure

    def cget(self, k):
        return self._cfg.get(k)

    def __setitem__(self, k, v):
        self._cfg[k] = v

    def __getitem__(self, k):
        return self._cfg.get(k, 0)

    def bind(self, seq, fn=None, add=None):
        self._binds[seq] = fn

    def winfo_width(self): return 900
    def winfo_height(self): return 600
    def winfo_children(self): return list(self._children)
    def winfo_screenwidth(self): return 1920
    def winfo_screenheight(self): return 1080
    def nametowidget(self, name): return _registry[name]
    def bbox(self, *a): return (0, 0, 10, 10)
    def after(self, ms, fn=None, *a): return 1
    def get_children(self, *a): return ()
    def insert(self, *a, **k): return next(_ids)


class _Var:
    def __init__(self, master=None, value=None, **kw):
        self._v = "" if value is None else value
    def get(self): return self._v
    def set(self, v): self._v = v
    def trace_add(self, *a, **k): pass


class _Entry(_Base):
    def get(self):
        v = self._cfg.get("textvariable")
        return v.get() if v is not None else ""


class _Scale(_Base):
    def set(self, v):
        self._val = v
        cmd = self._cfg.get("command")
        if cmd:
            cmd(v)


class _Notebook(_Base):
    def __init__(self, master=None, **kw):
        super().__init__(master, **kw)
        self._tabs = []
        self._sel = None
    def add(self, child, **kw):
        self._tabs.append(child)
        if self._sel is None:
            self._sel = child
    def tabs(self):
        return [c._name for c in self._tabs]
    def select(self, arg=None):
        if arg is None:
            return self._sel._name if self._sel is not None else ""
        self._sel = arg if not isinstance(arg, str) else _registry[arg]


class _Text(_Base):
    def __init__(self, *a, **k):
        super().__init__(*a, **k); self._buf = ""
    def insert(self, idx, s, *a): self._buf += s


def install():
    tk = types.ModuleType("tkinter")
    for n in ("Tk", "Frame", "Label", "Canvas", "Toplevel", "Button", "Listbox", "Checkbutton", "Radiobutton"):
        setattr(tk, n, type(n, (_Base,), {}))
    tk.Entry = _Entry; tk.Scale = _Scale; tk.Text = _Text
    tk.StringVar = tk.IntVar = tk.DoubleVar = tk.BooleanVar = _Var
    tk.TclError = type("TclError", (Exception,), {})
    tk.END, tk.LAST, tk.NORMAL, tk.DISABLED = "end", "last", "normal", "disabled"
    ttk = types.ModuleType("tkinter.ttk")
    for n in ("Frame", "Label", "Combobox", "Treeview", "Scrollbar", "Progressbar", "Checkbutton", "Style", "Button"):
        setattr(ttk, n, type(n, (_Base,), {}))
    ttk.Entry = _Entry; ttk.Scale = _Scale; ttk.Notebook = _Notebook
    font = types.ModuleType("tkinter.font")
    font.families = lambda root=None: ("Segoe UI", "Consolas")
    font.Font = type("Font", (_Base,), {})
    mb = types.ModuleType("tkinter.messagebox")
    mb.showinfo = lambda *a, **k: calls["showinfo"].append(a)
    mb.showerror = lambda *a, **k: calls["showerror"].append(a)
    mb.askyesno = lambda *a, **k: (calls["askyesno"].append(a) or True)
    tk.ttk, tk.font, tk.messagebox = ttk, font, mb
    sys.modules.update({"tkinter": tk, "tkinter.ttk": ttk, "tkinter.font": font, "tkinter.messagebox": mb})
    be = types.ModuleType("matplotlib.backends.backend_tkagg")

    class FigureCanvasTkAgg(FigureCanvasAgg):
        def __init__(self, figure, master=None):
            super().__init__(figure)
            self._w = _Base(master)
        def get_tk_widget(self): return self._w
        def draw_idle(self): self.draw()

    class NavigationToolbar2Tk(_Base):
        def __init__(self, canvas, window, **k): super().__init__(window)
        def update(self): pass

    be.FigureCanvasTkAgg, be.NavigationToolbar2Tk = FigureCanvasTkAgg, NavigationToolbar2Tk
    sys.modules["matplotlib.backends.backend_tkagg"] = be


# ---------------------------------------------------------------- Canvas yang merekam item lalu dirender ke PNG (pratinjau visual kasar)
def _make_canvas_class():
    from PIL import Image, ImageDraw, ImageFont
    import matplotlib
    import os
    font_path = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans.ttf")
    bold_path = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans-Bold.ttf")

    def _font(spec):
        size, bold = 10, False
        if isinstance(spec, (tuple, list)):
            size = int(abs(spec[1])) if len(spec) > 1 else 10
            bold = len(spec) > 2 and "bold" in str(spec[2])
        return ImageFont.truetype(bold_path if bold else font_path, max(int(size * 1.25), 7))

    class Canvas(_Base):
        def __init__(self, master=None, **kw):
            super().__init__(master, **kw)
            self._items = []
            self._w, self._h = kw.get("width", 900), kw.get("height", 600)
        def winfo_width(self): return self._w
        def winfo_height(self): return self._h
        def delete(self, *a): self._items = []
        def _add(self, kind, args, kw):
            self._items.append((kind, args, kw)); return len(self._items)
        def create_rectangle(self, *a, **k): return self._add("rect", a, k)
        def create_oval(self, *a, **k): return self._add("oval", a, k)
        def create_polygon(self, *a, **k): return self._add("poly", a, k)
        def create_line(self, *a, **k): return self._add("line", a, k)
        def create_text(self, *a, **k): return self._add("text", a, k)
        def create_arc(self, *a, **k): return self._add("arc", a, k)
        def itemconfigure(self, item, **kw):
            if 1 <= item <= len(self._items):
                self._items[item - 1][2].update(kw)
        def snapshot(self, path, w=None, h=None, bg="#0a1120"):
            w, h = w or self._w, h or self._h
            img = Image.new("RGB", (int(w), int(h)), self._cfg.get("bg", bg))
            d = ImageDraw.Draw(img)
            for kind, a, k in self._items:
                fill = k.get("fill") or None
                outline = k.get("outline") or None
                if kind in ("rect", "oval"):
                    x0, y0, x1, y1 = a[:4]
                    (d.rectangle if kind == "rect" else d.ellipse)([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=fill, outline=outline, width=int(k.get("width", 1) or 1))
                elif kind == "poly":
                    pts = list(a)
                    d.polygon(list(zip(pts[0::2], pts[1::2])), fill=fill, outline=outline)
                elif kind == "line":
                    pts = list(a)
                    d.line(list(zip(pts[0::2], pts[1::2])), fill=fill or "#ffffff", width=max(int(k.get("width", 1)), 1))
                elif kind == "text":
                    x, y = a[:2]
                    f = _font(k.get("font"))
                    t = str(k.get("text", ""))
                    anchor = {"w": "lm", "e": "rm", "center": "mm", None: "mm"}.get(k.get("anchor"), "mm")
                    d.text((x, y), t, fill=fill or "#ffffff", font=f, anchor=anchor)
                elif kind == "arc":
                    x0, y0, x1, y1 = a[:4]
                    st, ex = k.get("start", 0), k.get("extent", 90)
                    lo, hi = min(st, st + ex), max(st, st + ex)
                    if abs(ex) > 0.01:
                        d.arc([x0, y0, x1, y1], start=-hi, end=-lo, fill=outline or "#ffffff", width=int(k.get("width", 1)))
            img.save(path)
    return Canvas


_orig_install = install


def install():  # noqa: F811
    _orig_install()
    sys.modules["tkinter"].Canvas = _make_canvas_class()
