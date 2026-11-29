"""Calm Green Tech theme for the TBRGS GUI: palette, fonts, rounded ("squircle") widgets
and ttk styles. Tkinter has no native rounded corners, so Card and RoundedButton draw
their own smoothed rounded rectangles on a Canvas."""
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# ---- palette (the five colours from the reference, plus a few derived shades) ----
BG = "#111418"        # deep blue   - window background
PANEL = "#12191C"     # deep cyan   - header, status bar, inactive tabs
TEAL = "#3F8573"      # teal        - secondary accent
VIVID = "#61E0B0"     # vivid teal  - primary accent
SOFT = "#B2F0DF"      # soft teal   - headings, hover
CARD = "#182126"      # raised card surface (derived)
FIELD = "#0E1316"     # inputs and tables (derived)
BORDER = "#263338"
TEXT = "#E8F5F0"
MUTED = "#8AA39B"
DANGER = "#FF6B6B"

ROUTE_COLOURS = ["#61E0B0", "#5AA9FF", "#FFD166", "#C792EA", "#FF8A65"]

FONT = {}


def setup_fonts(root):
    """Pick the best available font family and define the size scale."""
    available = set(tkfont.families(root))
    family = next((f for f in ("Inter", "Segoe UI Variable Text", "Segoe UI", "SF Pro Text",
                               "Helvetica Neue", "Ubuntu", "DejaVu Sans") if f in available),
                  "TkDefaultFont")
    FONT.update(
        body=(family, 11), small=(family, 10), bold=(family, 11, "bold"),
        button=(family, 11, "bold"), h2=(family, 14, "bold"), h1=(family, 24, "bold"),
    )


def round_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    """Rounded rectangle; the smoothed polygon gives a squircle-like corner."""
    r = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    points = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
              x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(points, smooth=True, **kwargs)


class Card(tk.Frame):
    """A rounded panel. Put child widgets in `card.body`."""

    def __init__(self, parent, bg=BG, fill=CARD, border=BORDER, radius=20, padx=16, pady=14):
        super().__init__(parent, bg=bg)
        self._fill, self._border, self._radius = fill, border, radius
        self._canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self._canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.body = tk.Frame(self, bg=fill)
        self.body.pack(fill="both", expand=True, padx=padx, pady=pady)
        self.bind("<Configure>", self._draw)

    def _draw(self, _event=None):
        self._canvas.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        round_rect(self._canvas, 1, 1, w - 1, h - 1, self._radius,
                   fill=self._fill, outline=self._border)


def field(parent, bg=CARD):
    """A small rounded, dark input well. Pack an Entry/Combobox/Spinbox into `.body`."""
    return Card(parent, bg=bg, fill=FIELD, border=BORDER, radius=14, padx=8, pady=3)


class RoundedButton(tk.Canvas):
    """Pill/squircle button. kind: 'primary' (filled) or 'secondary' (outlined)."""

    def __init__(self, parent, text, command=None, kind="primary", bg=CARD,
                 padx=16, pady=9, radius=16):
        measure = tkfont.Font(font=FONT["button"])
        super().__init__(parent, width=measure.measure(text) + 2 * padx,
                         height=measure.metrics("linespace") + 2 * pady,
                         bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._text, self._command, self._kind = text, command, kind
        self._radius, self._state, self._hover, self._down = radius, "normal", False, False
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Configure>", lambda e: self._draw())

    def configure(self, cnf=None, **kwargs):
        options = dict(cnf or {}, **kwargs)
        redraw = False
        if "state" in options:
            self._state = options.pop("state")
            super().configure(cursor="hand2" if self._state == "normal" else "arrow")
            redraw = True
        if "text" in options:
            self._text = options.pop("text")
            redraw = True
        if options:
            super().configure(**options)
        if redraw:
            self._draw()

    config = configure

    def _colours(self):
        if self._state != "normal":
            return "#1C2529", BORDER, MUTED
        if self._kind == "primary":
            return (SOFT if self._hover else VIVID), (SOFT if self._hover else VIVID), BG
        return ("#22323A" if self._hover else CARD), (VIVID if self._hover else BORDER), TEXT

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        fill, outline, text = self._colours()
        round_rect(self, 1, 1, w - 1, h - 1, self._radius, fill=fill, outline=outline)
        self.create_text(w / 2, h / 2 + (1 if self._down else 0), text=self._text,
                         fill=text, font=FONT["button"])

    def _set_hover(self, value):
        self._hover = value
        self._draw()

    def _press(self, _event):
        if self._state == "normal":
            self._down = True
            self._draw()

    def _release(self, event):
        was_down, self._down = self._down, False
        self._draw()
        inside = 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height()
        if was_down and inside and self._command:
            self._command()


class ScrollFrame(ttk.Frame):
    """A vertically scrollable page. Build your widgets inside `.body`.

    Scrolls with the mouse wheel (while the pointer is over the page) or the scrollbar.
    The body stretches to the window width, and to the window height when the content
    is shorter, so expanding widgets still fill the page.
    """

    def __init__(self, parent, padding=(4, 14, 4, 4)):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas, padding=padding)
        self._window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._on_resize)
        self.canvas.bind("<Configure>", self._on_resize)
        self.bind("<Enter>", self._bind_wheel)
        self.bind("<Leave>", self._unbind_wheel)

    def _on_resize(self, _event=None):
        width = self.canvas.winfo_width()
        height = max(self.canvas.winfo_height(), self.body.winfo_reqheight())
        self.canvas.itemconfigure(self._window, width=width, height=height)
        self.canvas.configure(scrollregion=(0, 0, width, height))

    def _bind_wheel(self, _event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)
        self.canvas.bind_all("<Button-4>", self._on_wheel)
        self.canvas.bind_all("<Button-5>", self._on_wheel)

    def _unbind_wheel(self, _event=None):
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.canvas.unbind_all(sequence)

    def _on_wheel(self, event):
        if self.body.winfo_reqheight() <= self.canvas.winfo_height():
            return  # nothing to scroll
        up = event.num == 4 or getattr(event, "delta", 0) > 0
        self.canvas.yview_scroll(-3 if up else 3, "units")


def apply_theme(root):
    """Configure fonts, window colour and every ttk style used by the app."""
    setup_fonts(root)
    root.configure(bg=BG)
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", VIVID)
    root.option_add("*TCombobox*Listbox.selectForeground", BG)
    root.option_add("*TCombobox*Listbox.font", FONT["body"])

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, font=FONT["body"], bordercolor=BORDER,
                troughcolor=FIELD, focuscolor=BG)

    # frames and labels
    s.configure("TFrame", background=BG)
    s.configure("TLabel", background=BG, foreground=TEXT)
    s.configure("Title.TLabel", font=FONT["h1"], foreground=VIVID)
    s.configure("Subtitle.TLabel", foreground=MUTED, font=FONT["body"])
    s.configure("Card.TLabel", background=CARD, foreground=TEXT)
    s.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=FONT["small"])
    s.configure("Heading.TLabel", background=CARD, foreground=SOFT, font=FONT["h2"])
    s.configure("Summary.TLabel", background=BG, foreground=VIVID, font=FONT["h2"])
    s.configure("Status.TLabel", background=PANEL, foreground=MUTED, font=FONT["small"])

    # tabs
    s.configure("TNotebook", background=BG, borderwidth=0, tabmargins=[0, 0, 0, 0],
                bordercolor=BG, lightcolor=BG, darkcolor=BG)
    s.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=[22, 11],
                font=FONT["bold"], borderwidth=0, bordercolor=BG, lightcolor=PANEL, darkcolor=PANEL)
    s.map("TNotebook.Tab",
          background=[("selected", VIVID), ("active", "#1A2428")],
          foreground=[("selected", BG), ("active", SOFT)],
          lightcolor=[("selected", VIVID)], darkcolor=[("selected", VIVID)],
          bordercolor=[("selected", VIVID)],
          # keep the active tab the same size as the others (clam would shrink/shift it)
          padding=[("selected", [22, 11])], expand=[("selected", [0, 0, 0, 0])])

    # inputs (sit inside a rounded `field`, so they are borderless)
    for name in ("TCombobox", "TEntry", "TSpinbox"):
        s.configure(f"Flat.{name}", fieldbackground=FIELD, background=FIELD, foreground=TEXT,
                    bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD, borderwidth=0,
                    arrowcolor=VIVID, insertcolor=VIVID, padding=6,
                    selectbackground=TEAL, selectforeground=TEXT)
    s.map("Flat.TCombobox", fieldbackground=[("readonly", FIELD)],
          foreground=[("readonly", TEXT)], background=[("active", FIELD)])
    s.map("Flat.TSpinbox", background=[("active", FIELD)])

    # radio and check buttons
    for name in ("TRadiobutton", "TCheckbutton"):
        s.configure(f"Card.{name}", background=CARD, foreground=TEXT,
                    indicatorbackground=FIELD, indicatorforeground=FIELD,
                    upperbordercolor=BORDER, lowerbordercolor=BORDER, focuscolor=CARD)
        s.map(f"Card.{name}", background=[("active", CARD)],
              indicatorbackground=[("selected", FIELD)],
              # clam draws the dot / tick with indicatorforeground (not indicatorcolor)
              indicatorforeground=[("selected", VIVID)],
              upperbordercolor=[("selected", VIVID), ("active", VIVID)],
              lowerbordercolor=[("selected", VIVID), ("active", VIVID)],
              foreground=[("active", SOFT)])

    # tables
    s.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT,
                rowheight=32, borderwidth=0, font=FONT["body"],
                bordercolor=CARD, lightcolor=CARD, darkcolor=CARD)
    s.map("Treeview", background=[("selected", VIVID)], foreground=[("selected", BG)])
    s.configure("Treeview.Heading", background=PANEL, foreground=SOFT, font=FONT["bold"],
                relief="flat", padding=[8, 8], borderwidth=0)
    s.map("Treeview.Heading", background=[("active", "#1A2428")])

    s.configure("Vertical.TScrollbar", background=BORDER, troughcolor=FIELD, arrowcolor=VIVID,
                borderwidth=0)