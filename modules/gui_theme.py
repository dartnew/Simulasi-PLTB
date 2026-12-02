"""Palet warna dan styling Tkinter/ttk bertema gelap modern."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

T = {
    "BG": "#0a1120",
    "PANEL": "#0f1830",
    "CARD": "#15213b",
    "CARD2": "#1b2a4a",
    "BORDER": "#263553",
    "TEXT": "#e8eefb",
    "MUTED": "#8fa1c0",
    "SUBTLE": "#5d6f90",
    "TEAL": "#2dd4bf",
    "GREEN": "#34d399",
    "ORANGE": "#fb923c",
    "BLUE": "#60a5fa",
    "RED": "#f87171",
    "AMBER": "#fbbf24",
    "PURPLE": "#a78bfa",
    "PINK": "#f472b6",
}

SCEN_COLORS = {
    "S1": T["ORANGE"],
    "S2": T["GREEN"],
    "S3": T["PURPLE"],
    "S4": T["PINK"],
}


def mix(c1: str, c2: str, t: float) -> str:
    tc = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = round(r1 + (r2 - r1) * tc)
    g = round(g1 + (g2 - g1) * tc)
    b = round(b1 + (b2 - b1) * tc)
    return f"#{r:02x}{g:02x}{b:02x}"


def style_ttk(root: tk.Misc) -> None:
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass

    st.configure(".", background=T["BG"], foreground=T["TEXT"], fieldbackground=T["CARD"])
    st.configure("TFrame", background=T["BG"])
    st.configure("Panel.TFrame", background=T["PANEL"])
    st.configure("Card.TFrame", background=T["CARD"])
    st.configure("TLabel", background=T["BG"], foreground=T["TEXT"], font=("Segoe UI", 9))
    st.configure("Muted.TLabel", background=T["BG"], foreground=T["MUTED"], font=("Segoe UI", 8))

    st.configure("TNotebook", background=T["BG"], borderwidth=0)
    st.configure(
        "TNotebook.Tab",
        background=T["PANEL"],
        foreground=T["MUTED"],
        padding=(12, 6),
        font=("Segoe UI", 9, "bold"),
        borderwidth=0,
    )
    st.map(
        "TNotebook.Tab",
        background=[("selected", T["CARD2"]), ("active", T["CARD"])],
        foreground=[("selected", T["TEXT"]), ("active", T["TEXT"])],
    )

    st.configure(
        "Accent.TButton",
        background=T["TEAL"],
        foreground="#07131d",
        font=("Segoe UI", 9, "bold"),
        padding=(10, 5),
        borderwidth=0,
    )
    st.map("Accent.TButton", background=[("active", "#5eead4"), ("disabled", T["BORDER"])])

    st.configure(
        "Dark.TButton",
        background=T["CARD2"],
        foreground=T["TEXT"],
        font=("Segoe UI", 9),
        padding=(8, 4),
        borderwidth=1,
    )
    st.map("Dark.TButton", background=[("active", T["BORDER"])])

    st.configure(
        "Treeview",
        background=T["CARD"],
        fieldbackground=T["CARD"],
        foreground=T["TEXT"],
        rowheight=24,
        borderwidth=0,
        font=("Segoe UI", 9),
    )
    st.configure(
        "Treeview.Heading",
        background=T["CARD2"],
        foreground=T["TEXT"],
        font=("Segoe UI", 9, "bold"),
        relief="flat",
    )
    st.map("Treeview", background=[("selected", T["BORDER"])])

    st.configure(
        "Horizontal.TProgressbar",
        troughcolor=T["CARD"],
        background=T["TEAL"],
        borderwidth=0,
        thickness=8,
    )
