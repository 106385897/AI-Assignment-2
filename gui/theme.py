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
ROW_HOVER = "#1E3D36"     # dropdown row under the mouse / keyboard marker
ROW_CURRENT = "#1B2A2F"   # dropdown row that is the current choice
GLOW = "#2B7562"          # header glow (strongest at the top centre)
EDGE = "#34484F"          # light top edge of a card (the "glass" highlight)
SHADOW_1 = "#0F1317"      # soft outer shadow under a card
SHADOW_2 = "#0B0E10"      # tighter, darker shadow right under a card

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
    """A rounded panel. Put child widgets in `card.body`.

    depth=True (panels) draws a soft two-layer shadow under the card and a light
    top edge, so it looks raised. depth=False (input wells, small buttons) stays flat."""

    SHADOW_ROOM = 5      # pixels at the bottom reserved for the shadow

    def __init__(self, parent, bg=BG, fill=CARD, border=BORDER, radius=20, padx=16, pady=14,
                 depth=True):
        super().__init__(parent, bg=bg)
        self._fill, self._border, self._radius, self._depth = fill, border, radius, depth
        self._canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self._canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.body = tk.Frame(self, bg=fill)
        bottom = pady + (self.SHADOW_ROOM if depth else 0)
        self.body.pack(fill="both", expand=True, padx=padx, pady=(pady, bottom))
        self.bind("<Configure>", self._draw)

    def _draw(self, _event=None):
        c = self._canvas
        c.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if not self._depth:
            round_rect(c, 1, 1, w - 1, h - 1, self._radius, fill=self._fill, outline=self._border)
            return
        bottom = h - self.SHADOW_ROOM
        round_rect(c, 0, 3, w, h, self._radius + 2, fill=SHADOW_1, outline="")
        round_rect(c, 2, 4, w - 2, h - 1, self._radius, fill=SHADOW_2, outline="")
        round_rect(c, 1, 1, w - 1, bottom, self._radius, fill=EDGE, outline=self._border)
        round_rect(c, 2, 2, w - 2, bottom, self._radius, fill=self._fill, outline="")


def field(parent, bg=CARD):
    """A small rounded, dark input well. Pack an Entry/Combobox/Spinbox into `.body`."""
    return Card(parent, bg=bg, fill=FIELD, border=BORDER, radius=14, padx=8, pady=3,
                depth=False)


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


def _rgb(hex_colour):
    return [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]


def make_glow(width, height):
    """Header background: a soft teal glow, strongest at the top centre, fading to the
    window colour at the bottom edge so it joins the page with no visible seam."""
    import numpy as np
    from PIL import Image, ImageTk
    x = np.linspace(-1, 1, max(width, 2))[None, :]
    y = np.linspace(0, 1, height)[:, None]
    strength = np.exp(-(x / 0.9) ** 2) * (1 - y) ** 1.0       # 0 on the last row
    base, glow = np.array(_rgb(BG), float), np.array(_rgb(GLOW), float)
    pixels = base + (glow - base) * (strength * 1.0)[..., None]
    return ImageTk.PhotoImage(Image.fromarray(pixels.astype("uint8")))


class HeaderBar(tk.Canvas):
    """Top bar drawn on a gradient: title on the left, the first pages as centred pills,
    the last page (Settings) as a pill on the far right.

    pages: [(key, title), ...]. command(key) is called on click; step_command(+1/-1)
    on the Left / Right arrow keys (after a pill has been clicked)."""

    HEIGHT = 74

    def __init__(self, parent, brand, subtitle, pages, command, step_command):
        super().__init__(parent, height=self.HEIGHT, bg=BG, highlightthickness=0, bd=0,
                         takefocus=0)
        self.brand, self.subtitle, self.pages = brand, subtitle, pages
        self.command, self.step_command = command, step_command
        self.selected = self.hover = None
        self._boxes, self._items, self._width, self._photo = {}, {}, 0, None
        self._brand_font = tkfont.Font(font=(FONT["h1"][0], 20, "bold"))
        self._tab_font = tkfont.Font(font=FONT["bold"])
        self.bind("<Configure>", self._on_configure)
        self.bind("<Motion>", lambda e: self._set_hover(self._pill_at(e.x, e.y)))
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self.bind("<Button-1>", self._on_click)
        self.bind("<Left>", lambda e: self.step_command(-1))
        self.bind("<Right>", lambda e: self.step_command(1))

    def set_selected(self, key):
        previous, self.selected = self.selected, key
        for name in (previous, key):
            if name in self._items:
                self._style(name)

    def _on_configure(self, event):
        if event.width != self._width and event.width > 50:
            self._width = event.width
            self._draw()

    def _draw(self):
        self.delete("all")
        w, cy = self._width, 32
        self._photo = make_glow(w, self.HEIGHT)
        self.create_image(0, 0, image=self._photo, anchor="nw")
        self.create_text(24, cy, text=self.brand, anchor="w", fill=SOFT, font=self._brand_font)
        sub_x = 24 + self._brand_font.measure(self.brand) + 12
        self.create_text(sub_x, cy + 3, text=self.subtitle, anchor="w", fill="#A9C4BA",
                         font=FONT["body"])

        pill_h, pad, gap = 36, 20, 6
        keys = [key for key, _ in self.pages]
        widths = {key: self._tab_font.measure(title) + 2 * pad for key, title in self.pages}
        centred, last = keys[:-1], keys[-1]
        total = sum(widths[key] for key in centred) + gap * (len(centred) - 1)
        left, starts = (w - total) / 2, {}
        for key in centred:
            starts[key] = left
            left += widths[key] + gap
        starts[last] = w - 24 - widths[last]

        self._boxes, self._items = {}, {}
        for key, title in self.pages:
            x1, y1 = starts[key], cy - pill_h / 2
            x2, y2 = x1 + widths[key], cy + pill_h / 2
            shape = round_rect(self, x1, y1, x2, y2, pill_h / 2, fill="", outline="")
            text = self.create_text((x1 + x2) / 2, cy, text=title, font=FONT["bold"])
            self._boxes[key], self._items[key] = (x1, y1, x2, y2), (shape, text)
        for key in keys:
            self._style(key)

    def _style(self, key):
        shape, text = self._items[key]
        if key == self.selected:
            fill, colour = VIVID, BG
        elif key == self.hover:
            fill, colour = "#2A4A43", SOFT
        else:
            fill, colour = "", "#B4CCC3"
        self.itemconfigure(shape, fill=fill, outline=fill)
        self.itemconfigure(text, fill=colour)

    def _pill_at(self, x, y):
        for key, (x1, y1, x2, y2) in self._boxes.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                return key
        return None

    def _set_hover(self, key):
        if key == self.hover:
            return
        previous, self.hover = self.hover, key
        self.configure(cursor="hand2" if key else "")
        for name in (previous, key):
            if name in self._items:
                self._style(name)

    def _on_click(self, event):
        key = self._pill_at(event.x, event.y)
        if key:
            self.focus_set()            # so Left / Right move between pages
            self.command(key)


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
    # larger text in the dropdown list so it is easy to read and pick from
    root.option_add("*TCombobox*Listbox.font", (FONT["body"][0], 12))

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, font=FONT["body"], bordercolor=BORDER,
                troughcolor=FIELD, focuscolor=BG)

    # frames and labels
    s.configure("TFrame", background=BG)
    s.configure("Card.TFrame", background=CARD)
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
    # remove the focus ring inside tabs (the black outline that appears on click)
    s.layout("TNotebook.Tab", [("Notebook.tab", {"sticky": "nswe", "children": [
        ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
            ("Notebook.label", {"side": "top", "sticky": ""})]})]})])

    # inputs (sit inside a rounded `field`, so they are borderless).
    # Selected text is drawn in the field's own colours, so it is never visible (no flash,
    # no unreadable highlight). The clam theme draws a blue ring on focus; keep the border
    # the same colour as the field instead.
    for name in ("TCombobox", "TEntry", "TSpinbox"):
        s.configure(f"Flat.{name}", fieldbackground=FIELD, background=FIELD, foreground=TEXT,
                    bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD, borderwidth=0,
                    arrowcolor=VIVID, insertcolor=VIVID, padding=6,
                    selectbackground=FIELD, selectforeground=TEXT)
        s.map(f"Flat.{name}",
              bordercolor=[("focus", FIELD), ("hover", FIELD)],
              lightcolor=[("focus", FIELD), ("hover", FIELD)],
              darkcolor=[("focus", FIELD), ("hover", FIELD)],
              selectbackground=[("focus", FIELD)],
              selectforeground=[("focus", TEXT)])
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

    # slim, quiet scrollbar: thin thumb, no arrows, blends into the background
    s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    s.configure("Vertical.TScrollbar", background="#1F2A2F", troughcolor=BG, bordercolor=BG,
                lightcolor="#1F2A2F", darkcolor="#1F2A2F", borderwidth=0, width=8,
                arrowsize=8, relief="flat")
    s.map("Vertical.TScrollbar", background=[("active", BORDER), ("pressed", TEAL)],
          lightcolor=[("active", BORDER), ("pressed", TEAL)],
          darkcolor=[("active", BORDER), ("pressed", TEAL)])