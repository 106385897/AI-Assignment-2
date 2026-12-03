"""TBRGS desktop GUI (Tkinter).

Run from the project root:   python -m gui.app

Tabs:
  1. Route Finder          - top-5 traffic-aware routes with a network map
  2. Algorithm Comparison  - the seven Part A algorithms on one trip
  3. Model Results         - LSTM / GRU / Random Forest comparison
  4. Settings              - default values, assumptions and known limitations
"""
import math
import os
import queue
import re
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from gui import backend
from gui import theme
from gui.theme import Card, HeaderBar, RoundedButton, ScrollFrame, field


class BackgroundRunner:
    """Run slow work in a thread and deliver the result on the Tk main thread."""

    def __init__(self, root):
        self.root = root
        self.results = queue.Queue()
        self.root.after(100, self._poll)

    def run(self, work, on_done, on_error):
        def target():
            try:
                self.results.put((on_done, work()))
            except Exception as error:  # reported to the user, never crashes the thread
                self.results.put((on_error, error))
        threading.Thread(target=target, daemon=True).start()

    def _poll(self):
        try:
            while True:
                callback, value = self.results.get_nowait()
                try:
                    callback(value)
                except Exception as error:  # one bad result must not stop the loop
                    messagebox.showerror("Unexpected error",
                                         f"{type(error).__name__}: {error}")
        except queue.Empty:
            pass
        self.root.after(100, self._poll)


def quiet_selection(widget):
    """Never leave the text highlighted after focusing, clicking or stepping a value."""
    def clear(_event=None):
        widget.after_idle(lambda: widget.selection_clear())
    for sequence in ("<FocusIn>", "<ButtonRelease-1>", "<<Increment>>", "<<Decrement>>",
                     "<KeyRelease-Up>", "<KeyRelease-Down>"):
        widget.bind(sequence, clear, add="+")


class SitePicker(ttk.Frame):
    """Choose a SCATS site. One job, a few simple behaviours:

        [ 2827  EASTERN FWY/BULLEEN/THOMPSONS ]  [ v ]

      * The box holds the SCATS number; the intersection name sits next to it.
      * The arrow is its own button. It always opens the FULL list of sites,
        scrolled to the current choice.
      * Typing a number (or part of a name) never hides sites: the list jumps to the
        first match and marks it. Enter picks the marked row, Esc closes the list.
      * Click a row to choose it. Clicking anywhere else closes the list.
    """
    MAX_ROWS = 8
    IGNORED_KEYS = {"Up", "Down", "Left", "Right", "Return", "Tab", "Escape", "Shift_L",
                    "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Caps_Lock"}

    def __init__(self, parent, variable):
        super().__init__(parent, style="Card.TFrame")
        self.var = variable
        self.sites, self.rows = {}, []
        self.popup = self.canvas = self.inner = self.scrollbar = None
        self.marked, self.row_height, self._visible = None, 0, False
        family = theme.FONT["body"][0]
        self._num_font, self._text_font = (family, 12, "bold"), (family, 12)

        self.columnconfigure(0, weight=1)
        # the typing box: number + name
        self.well = field(self)
        self.well.grid(row=0, column=0, sticky="nsew")
        self.entry = ttk.Entry(self.well.body, textvariable=variable, width=6, style="Flat.TEntry")
        self.entry.pack(side="left")
        self.name = tk.Label(self.well.body, text="", bg=theme.FIELD, fg=theme.MUTED,
                             font=theme.FONT["small"], anchor="w")
        self.name.pack(side="left", fill="x", expand=True, padx=(10, 6))
        self.name.bind("<Button-1>", lambda e: self.entry.focus_set())

        # the arrow: a separate button
        self.button = Card(self, bg=theme.CARD, fill=theme.FIELD, radius=14, padx=14, pady=3,
                           depth=False)
        self.button.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.arrow = tk.Label(self.button.body, text="\u25BE", bg=theme.FIELD, fg=theme.VIVID,
                              font=self._text_font, cursor="hand2")
        self.arrow.pack(expand=True)
        for widget in (self.button, self.button._canvas, self.button.body, self.arrow):
            widget.bind("<Button-1>", self._on_arrow)
            widget.bind("<Enter>", lambda e: self.arrow.config(fg=theme.SOFT))
            widget.bind("<Leave>", lambda e: self.arrow.config(fg=theme.VIVID))

        self._inside = {str(w) for w in (self.well, self.well._canvas, self.well.body, self.entry,
                                         self.name, self.button, self.button._canvas,
                                         self.button.body, self.arrow)}
        quiet_selection(self.entry)
        self.entry.bind("<KeyRelease>", self._on_key, add="+")
        self.entry.bind("<Down>", lambda e: self._move(1))
        self.entry.bind("<Up>", lambda e: self._move(-1))
        self.entry.bind("<Return>", self._on_return)
        self.entry.bind("<Escape>", lambda e: self._close())
        self.entry.bind("<Tab>", lambda e: self._close(), add="+")
        self.entry.bind("<Unmap>", lambda e: self._close())
        root = self.winfo_toplevel()
        root.bind("<Button-1>", self._on_root_click, add="+")
        root.bind("<Configure>", lambda e: self._close() if e.widget is root else None, add="+")
        variable.trace_add("write", lambda *_: self._show_name())

    # ---------------------------------------------------------- data
    def set_sites(self, sites):
        self.sites = sites
        if self.popup is not None:          # rebuild the list lazily with the new sites
            self.popup.destroy()
            self.popup = None
            self.rows, self._visible = [], False
        self._show_name()

    def _current_site(self):
        match = re.match(r"\d+", self.var.get().strip())
        return int(match.group()) if match else None

    def _show_name(self):
        site = self._current_site()
        self.name.config(text=self.sites[site]["name"] if site in self.sites else "")

    # ---------------------------------------------------- user actions
    def _on_arrow(self, _event=None):
        if self._visible:
            self._close()
        else:
            self._open_full()
            self.entry.focus_set()

    def _on_key(self, event):
        if event.keysym in self.IGNORED_KEYS or not self.sites:
            return
        if not self._visible:
            self._show()
        text = self.var.get().strip()
        index = None
        if text:
            index = next((i for i, row in enumerate(self.rows)
                          if str(row["site"]).startswith(text)), None)
            if index is None:
                low = text.lower()
                index = next((i for i, row in enumerate(self.rows)
                              if low in self.sites[row["site"]]["name"].lower()), None)
        self._mark(index, scroll="top" if index is not None else None)
        if index is None:
            self.canvas.yview_moveto(0)

    def _on_return(self, _event=None):
        if self._visible and self.marked is not None:
            self._pick(self.marked)
        else:
            self._close()
        return "break"

    def _move(self, step):
        if not self.sites:
            return "break"
        if not self._visible:
            if step > 0:
                self._open_full()
            return "break"
        index = 0 if self.marked is None else max(0, min(len(self.rows) - 1, self.marked + step))
        self._mark(index, scroll="visible")
        return "break"

    def _on_root_click(self, event):
        if self._visible and str(event.widget) not in self._inside:
            self._close()

    def _pick(self, index):
        self.var.set(str(self.rows[index]["site"]))     # the box keeps just the number
        self._close()
        self.entry.focus_set()
        self.entry.icursor("end")
        self.entry.selection_clear()

    # ------------------------------------------------------------ popup
    def _build_popup(self):
        self.popup = tk.Toplevel(self)
        self.popup.withdraw()
        self.popup.overrideredirect(True)
        try:
            self.popup.attributes("-topmost", True)
        except tk.TclError:
            pass
        border = tk.Frame(self.popup, bg=theme.BORDER, padx=1, pady=1)
        border.pack(fill="both", expand=True)
        holder = tk.Frame(border, bg=theme.FIELD)
        holder.pack(fill="both", expand=True)
        self.scrollbar = ttk.Scrollbar(holder, orient="vertical")
        self.canvas = tk.Canvas(holder, bg=theme.FIELD, highlightthickness=0, bd=0)
        self.scrollbar.configure(command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.inner = tk.Frame(self.canvas, bg=theme.FIELD)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.rows = [self._make_row(index, site) for index, site in enumerate(sorted(self.sites))]
        self.inner.update_idletasks()
        self.row_height = max(1, self.rows[0]["frame"].winfo_reqheight()) if self.rows else 1
        width = self.inner.winfo_reqwidth()                 # as wide as the longest name
        visible_rows = min(len(self.rows), self.MAX_ROWS)
        self.canvas.configure(width=width, height=visible_rows * self.row_height,
                              yscrollincrement=self.row_height,
                              scrollregion=(0, 0, width, len(self.rows) * self.row_height))
        if len(self.rows) > self.MAX_ROWS:
            self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left")
        for widget in (self.canvas, self.inner):
            self._bind_wheel(widget)

    def _make_row(self, index, site):
        frame = tk.Frame(self.inner, bg=theme.FIELD, cursor="hand2")
        frame.pack(fill="x")
        bar = tk.Frame(frame, width=3, bg=theme.FIELD)
        bar.pack(side="left", fill="y")
        number = tk.Label(frame, text=str(site), width=5, anchor="w", font=self._num_font,
                          fg=theme.VIVID, bg=theme.FIELD, pady=6)
        number.pack(side="left", padx=(10, 0))
        name = tk.Label(frame, text=self.sites[site]["name"], anchor="w", font=self._text_font,
                        fg=theme.TEXT, bg=theme.FIELD, pady=6)
        name.pack(side="left", fill="x", expand=True, padx=(8, 18))
        for widget in (frame, bar, number, name):
            widget.bind("<Enter>", lambda e, i=index: self._mark(i, scroll=None))
            widget.bind("<ButtonRelease-1>", lambda e, i=index: self._pick(i))
            self._bind_wheel(widget)
        return {"site": site, "frame": frame, "bar": bar, "number": number, "name": name}

    def _bind_wheel(self, widget):
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            widget.bind(sequence, self._on_wheel)

    def _on_wheel(self, event):
        if len(self.rows) > self.MAX_ROWS:
            up = event.num == 4 or getattr(event, "delta", 0) > 0
            self.canvas.yview_scroll(-2 if up else 2, "units")
        return "break"          # never scroll the page behind the list

    def _paint(self, index):
        row = self.rows[index]
        current = row["site"] == self._current_site()
        if index == self.marked:
            colour = theme.ROW_HOVER
        else:
            colour = theme.ROW_CURRENT if current else theme.FIELD
        for key in ("frame", "number", "name"):
            row[key].config(bg=colour)
        row["bar"].config(bg=theme.VIVID if current else colour)

    def _mark(self, index, scroll="visible"):
        previous, self.marked = self.marked, index
        if previous is not None and previous < len(self.rows):
            self._paint(previous)
        if index is None:
            return
        self._paint(index)
        total = self.row_height * len(self.rows)
        view = self.row_height * min(len(self.rows), self.MAX_ROWS)
        top, bottom = index * self.row_height, (index + 1) * self.row_height
        if total <= view or scroll is None:
            return
        if scroll == "top":
            self.canvas.yview_moveto(min(top, total - view) / total)
        else:
            offset = self.canvas.canvasy(0)
            if top < offset:
                self.canvas.yview_moveto(top / total)
            elif bottom > offset + view:
                self.canvas.yview_moveto((bottom - view) / total)

    def _show(self):
        if self.popup is None:
            self._build_popup()
        x = self.well.winfo_rootx()
        y = self.well.winfo_rooty() + self.well.winfo_height() + 4
        self.popup.geometry(f"+{x}+{y}")
        self.popup.deiconify()
        self.popup.lift()
        self._visible = True

    def _open_full(self):
        """Show every site, marked and scrolled to the current choice."""
        if not self.sites:
            return
        self._show()
        for index in range(len(self.rows)):
            self.marked = None
            self._paint(index)
        current = self._current_site()
        index = next((i for i, row in enumerate(self.rows) if row["site"] == current), None)
        if index is None:
            self.canvas.yview_moveto(0)
        else:
            self._mark(index, scroll="top")

    def _close(self):
        if self.popup is not None and self._visible:
            self.popup.withdraw()
        self._visible = False


class Stepper(tk.Frame):
    """Number-of-routes control:  [ - ]  5  [ + ]  (large buttons, limited to low..high)."""

    def __init__(self, parent, variable, low=1, high=5):
        super().__init__(parent, bg=theme.CARD)
        self.var, self.low, self.high = variable, low, high
        self.minus = RoundedButton(self, "\u2212", lambda: self._step(-1), kind="secondary",
                                   padx=14, pady=8)
        self.value = tk.Label(self, textvariable=variable, bg=theme.CARD, fg=theme.TEXT,
                              font=theme.FONT["h2"], width=3)
        self.plus = RoundedButton(self, "+", lambda: self._step(1), kind="secondary",
                                  padx=14, pady=8)
        self.minus.pack(side="left")
        self.value.pack(side="left")
        self.plus.pack(side="left")
        variable.trace_add("write", lambda *_: self._refresh())
        self._refresh()

    def _current(self):
        try:
            number = int(float(self.var.get()))
        except ValueError:
            number = self.high
        return max(self.low, min(self.high, number))

    def _step(self, change):
        self.var.set(str(max(self.low, min(self.high, self._current() + change))))

    def _refresh(self):
        number = self._current()
        self.minus.config(state="normal" if number > self.low else "disabled")
        self.plus.config(state="normal" if number < self.high else "disabled")


class TbrgsApp(tk.Tk):
    def __init__(self):
        super().__init__()
        backend.use_project_root()
        self.config_data = backend.load_config()
        self.title(self.config_data["gui"]["window_title"])
        self.geometry("1320x800")
        self.minsize(1120, 700)
        theme.apply_theme(self)

        self.runner = BackgroundRunner(self)
        self.graph = None
        self.sites = {}
        self.routes = []
        self.route_pair = (None, None)
        self.algorithm_rows = []
        self._figure_image = None
        self._figure_paths = {}
        self.status = tk.StringVar(value="Loading network...")

        self._build_ui()
        self.runner.run(backend.load_network, self._on_network_loaded, self._on_network_failed)

    # ------------------------------------------------------------ layout
    PAGES = [("route", "Route Finder"), ("algo", "Algorithm Comparison"),
             ("model", "Model Results"), ("settings", "Settings")]

    def _build_ui(self):
        # --- header: glow background, title left, tabs centred, Settings far right
        self.header = HeaderBar(self, "TBRGS", "Boroondara", self.PAGES,
                                self.show_page, self._step_page)
        self.header.pack(fill="x")

        # --- status bar (bottom): coloured dot + message
        bar = tk.Frame(self, bg=theme.PANEL)
        bar.pack(fill="x", side="bottom")
        self.status_dot = tk.Canvas(bar, width=12, height=12, bg=theme.PANEL,
                                    highlightthickness=0, bd=0)
        self.status_dot.pack(side="left", padx=(22, 0))
        self._dot = self.status_dot.create_oval(1, 1, 11, 11, fill="#FFD166", outline="")
        ttk.Label(bar, textvariable=self.status, style="Status.TLabel", anchor="w",
                  padding=(10, 8)).pack(side="left", fill="x", expand=True)

        # --- pages: only the selected one is shown
        self.page_area = tk.Frame(self, bg=theme.BG)
        self.page_area.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        self.pages, tabs, self.current_page = {}, {}, None
        for key, _title in self.PAGES:
            page = ttk.Frame(self.page_area)
            scroller = ScrollFrame(page)
            scroller.pack(fill="both", expand=True)
            self.pages[key] = page
            tabs[key] = scroller.body
        self._build_route_tab(tabs["route"])
        self._build_algorithm_tab(tabs["algo"])
        self._build_model_tab(tabs["model"])
        self._build_settings_tab(tabs["settings"])
        self.show_page("route")

    def show_page(self, key):
        if key == self.current_page:
            return
        if self.current_page:
            self.pages[self.current_page].pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        self.header.set_selected(key)
        self.current_page = key

    def _step_page(self, step):
        order = [key for key, _title in self.PAGES]
        key = order[(order.index(self.current_page) + step) % len(order)]
        self.show_page(key)
        self.header.focus_set()
        return "break"

    def _set_dot(self, colour):
        self.status_dot.itemconfigure(self._dot, fill=colour)

    def _build_route_tab(self, tab):
        tab.columnconfigure(0, weight=1)   # trip planner and routes take the spare width
        tab.columnconfigure(1, weight=0)   # the map keeps a fixed, narrower width
        tab.rowconfigure(0, weight=1)
        left = ttk.Frame(tab)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        right = Card(tab, bg=theme.BG, padx=10, pady=10)
        right.grid(row=0, column=1, sticky="ns")

        # --- trip planner card
        plan = Card(left)
        plan.pack(fill="x")
        body = plan.body
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="Plan a trip", style="Heading.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        ttk.Label(body, text="Origin (SCATS site)", style="CardMuted.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w")
        self.origin_var = tk.StringVar()
        self.origin_picker = SitePicker(body, self.origin_var)
        self.origin_picker.grid(row=2, column=0, columnspan=2, sticky="we", pady=(2, 8))

        ttk.Label(body, text="Destination (SCATS site)", style="CardMuted.TLabel").grid(
            row=3, column=0, columnspan=2, sticky="w")
        self.dest_var = tk.StringVar()
        self.dest_picker = SitePicker(body, self.dest_var)
        self.dest_picker.grid(row=4, column=0, columnspan=2, sticky="we", pady=(2, 8))

        self.traffic_var = tk.BooleanVar(value=self.config_data["routing"]["use_traffic"])
        ttk.Radiobutton(body, text="Traffic-aware", variable=self.traffic_var, value=True,
                        style="Card.TRadiobutton").grid(row=5, column=0, sticky="w", pady=4)
        ttk.Radiobutton(body, text="Distance only", variable=self.traffic_var, value=False,
                        style="Card.TRadiobutton").grid(row=5, column=1, sticky="w", pady=4)

        ttk.Label(body, text="Number of routes (1-5)", style="Card.TLabel").grid(
            row=6, column=0, sticky="w", pady=(4, 0))
        self.k_var = tk.StringVar(value=str(self.config_data["routing"]["max_routes"]))
        Stepper(body, self.k_var, 1, backend.MAX_ROUTES).grid(
            row=6, column=1, sticky="w", pady=(4, 0))

        buttons = tk.Frame(body, bg=theme.CARD)
        buttons.grid(row=7, column=0, columnspan=2, sticky="w", pady=(16, 0))
        self.find_button = RoundedButton(buttons, "Find routes", self.on_find_routes, kind="primary")
        self.find_button.pack(side="left", padx=(0, 8))
        for label, command in [("Swap", self.on_swap), ("Export CSV", self.on_export),
                               ("Open OSM map", self.on_open_osm_map)]:
            RoundedButton(buttons, label, command, kind="secondary").pack(side="left", padx=(0, 8))

        # --- results card
        results = Card(left)
        results.pack(fill="both", expand=True, pady=(14, 0))
        ttk.Label(results.body, text="Routes", style="Heading.TLabel").pack(anchor="w", pady=(0, 8))
        columns = ("route", "time", "distance", "sites", "source")
        self.route_table = ttk.Treeview(results.body, columns=columns, show="headings", height=5)
        for column, heading, width in [("route", "#", 36), ("time", "Time (min)", 90),
                                       ("distance", "km", 62), ("sites", "Sites", 58),
                                       ("source", "Data source", 240)]:
            self.route_table.heading(column, text=heading)
            self.route_table.column(column, width=width, anchor="w")
        self.route_table.pack(fill="x")
        self.route_table.bind("<<TreeviewSelect>>", self.on_route_selected)

        self.route_detail = ttk.Label(results.body, text="Select a route to see its path.",
                                      style="CardMuted.TLabel", wraplength=560, justify="left")
        self.route_detail.pack(anchor="w", pady=(10, 0))

        # --- map
        self.figure = Figure(figsize=(4.8, 5.2), dpi=100, facecolor=theme.CARD)
        self.figure.subplots_adjust(left=0.14, right=0.97, top=0.94, bottom=0.1)
        self.axes = self.figure.add_subplot(111)
        self.map_canvas = FigureCanvasTkAgg(self.figure, master=right.body)
        self.map_canvas.get_tk_widget().configure(bg=theme.CARD, highlightthickness=0)
        self.map_canvas.get_tk_widget().pack(fill="both", expand=True)
        right.body.configure(bg=theme.CARD)

    def _build_algorithm_tab(self, tab):
        intro = Card(tab)
        intro.pack(fill="x")
        ttk.Label(intro.body, text="Algorithm comparison", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(intro.body, wraplength=1100, justify="left", style="Card.TLabel", text=(
            "Runs BFS, DFS, GBFS, A*, UCS, CUS1 and CUS2 on the same traffic-aware graph, using the "
            "origin and destination chosen in the Route Finder tab. Each algorithm returns one path."
        )).pack(anchor="w", pady=(4, 12))
        self.algo_button = RoundedButton(intro.body, "Run all 7 algorithms", self.on_run_algorithms)
        self.algo_button.pack(anchor="w")

        table_card = Card(tab)
        table_card.pack(fill="both", expand=True, pady=(14, 0))
        columns = ("algorithm", "time", "hops", "nodes", "runtime", "best")
        self.algo_table = ttk.Treeview(table_card.body, columns=columns, show="headings", height=8)
        for column, heading, width in [("algorithm", "Algorithm", 140), ("time", "Travel time (min)", 160),
                                       ("hops", "Hops", 80), ("nodes", "Nodes created", 140),
                                       ("runtime", "Runtime (ms)", 130), ("best", "vs fastest", 130)]:
            self.algo_table.heading(column, text=heading)
            self.algo_table.column(column, width=width, anchor="w")
        self.algo_table.tag_configure("best", foreground=theme.VIVID)
        self.algo_table.pack(fill="x")
        self.algo_table.bind("<<TreeviewSelect>>", self.on_algorithm_selected)
        self.algo_detail = ttk.Label(table_card.body, text="Select an algorithm to see its path.",
                                     style="CardMuted.TLabel", wraplength=1100, justify="left")
        self.algo_detail.pack(anchor="w", pady=(12, 0))

    def _build_model_tab(self, tab):
        self.model_summary = ttk.Label(tab, text="", style="Summary.TLabel")
        self.model_summary.pack(anchor="w", pady=(0, 10))

        table_card = Card(tab)
        table_card.pack(fill="x")
        self.model_table = ttk.Treeview(table_card.body, show="headings", height=4)
        self.model_table.pack(fill="x")

        graph_card = Card(tab)
        graph_card.pack(fill="both", expand=True, pady=(14, 0))
        picker = tk.Frame(graph_card.body, bg=theme.CARD)
        picker.pack(fill="x")
        ttk.Label(picker, text="Comparison graph", style="Card.TLabel").pack(side="left")
        picker_field = field(picker)
        picker_field.pack(side="left", padx=10)
        self.figure_var = tk.StringVar()
        self.figure_box = ttk.Combobox(picker_field.body, textvariable=self.figure_var,
                                       state="readonly", width=34, style="Flat.TCombobox")
        self.figure_box.pack()
        self.figure_box.bind("<<ComboboxSelected>>", self.on_figure_selected)
        quiet_selection(self.figure_box)
        RoundedButton(picker, "Reload", self._load_model_results, kind="secondary").pack(side="left")
        self.figure_label = ttk.Label(graph_card.body, text="", style="Card.TLabel")
        self.figure_label.pack(fill="both", expand=True, pady=(10, 0))
        self._load_model_results()

    def _build_settings_tab(self, tab):
        defaults = Card(tab)
        defaults.pack(fill="x")
        body = defaults.body
        ttk.Label(body, text="Defaults (saved to config/config.yaml)",
                  style="Heading.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.default_origin = tk.StringVar(value=str(self.config_data["gui"]["default_origin"]))
        self.default_dest = tk.StringVar(value=str(self.config_data["gui"]["default_destination"]))
        self.default_k = tk.StringVar(value=str(self.config_data["routing"]["max_routes"]))
        self.default_traffic = tk.BooleanVar(value=self.config_data["routing"]["use_traffic"])

        ttk.Label(body, text="Default origin", style="Card.TLabel").grid(
            row=1, column=0, sticky="nw", pady=4)
        self.default_origin_picker = SitePicker(body, self.default_origin)
        self.default_origin_picker.grid(row=1, column=1, padx=14, pady=4, sticky="we")

        ttk.Label(body, text="Default destination", style="Card.TLabel").grid(
            row=2, column=0, sticky="nw", pady=4)
        self.default_dest_picker = SitePicker(body, self.default_dest)
        self.default_dest_picker.grid(row=2, column=1, padx=14, pady=4, sticky="we")

        ttk.Label(body, text="Default number of routes", style="Card.TLabel").grid(
            row=3, column=0, sticky="w", pady=4)
        Stepper(body, self.default_k, 1, backend.MAX_ROUTES).grid(
            row=3, column=1, padx=14, pady=4, sticky="w")
        body.columnconfigure(1, weight=1)

        ttk.Checkbutton(body, text="Traffic-aware by default", variable=self.default_traffic,
                        style="Card.TCheckbutton").grid(row=4, column=0, columnspan=2, sticky="w", pady=6)
        RoundedButton(body, "Save defaults", self.on_save_defaults).grid(
            row=5, column=0, sticky="w", pady=(6, 0))

        assumptions = Card(tab)
        assumptions.pack(fill="x", pady=14)
        ttk.Label(assumptions.body, text="Travel-time assumptions (from routing/travel_time.py)",
                  style="Heading.TLabel").pack(anchor="w", pady=(0, 6))
        values = backend.get_assumptions()
        text = "\n".join(f"{name}: {value}" for name, value in values.items()) or "Not available."
        ttk.Label(assumptions.body, text=text, justify="left", style="Card.TLabel").pack(anchor="w")

    # ------------------------------------------------------ network load
    def _on_network_loaded(self, result):
        self.graph, self.sites = result
        for picker in (self.origin_picker, self.dest_picker,
                       self.default_origin_picker, self.default_dest_picker):
            picker.set_sites(self.sites)
        # the boxes hold just the SCATS number; the name appears underneath
        for variable, key in [(self.origin_var, "default_origin"), (self.dest_var, "default_destination")]:
            variable.set(str(self.config_data["gui"][key]))
        self.draw_map()
        self._set_dot(theme.VIVID)
        self.status.set(f"Ready. {len(self.sites)} SCATS sites loaded.")

    def _on_network_failed(self, error):
        self._set_dot(theme.DANGER)
        self.status.set("Could not load the network.")
        messagebox.showerror("Startup error", f"{type(error).__name__}: {error}\n\n"
                             "Run the GUI from the project root with: python -m gui.app")

    # -------------------------------------------------------- route tab
    def _read_trip(self):
        """Validate origin and destination; raises ValueError with a friendly message."""
        if not self.sites:
            raise ValueError("The road network is not loaded yet. Please wait a moment "
                             "or restart the app.")
        start = backend.validate_site(self.origin_var.get(), self.sites)
        destination = backend.validate_site(self.dest_var.get(), self.sites)
        backend.validate_pair(start, destination)
        return start, destination

    def on_find_routes(self):
        try:
            start, destination = self._read_trip()
        except ValueError as error:
            messagebox.showerror("Invalid input", str(error))
            return
        use_traffic = self.traffic_var.get()
        count = backend.clamp_routes(self.k_var.get())
        self.k_var.set(str(count))
        self.find_button.config(state="disabled")
        self.status.set(f"Finding routes from {start} to {destination}...")
        self.runner.run(lambda: backend.get_top_routes(start, destination, use_traffic, count),
                        lambda routes: self._on_routes(routes, start, destination),
                        self._on_routes_failed)

    def _on_routes(self, routes, start, destination):
        self.find_button.config(state="normal")
        self.routes = routes
        self.route_pair = (start, destination)
        self.route_table.delete(*self.route_table.get_children())
        if not routes:
            self.draw_map()
            self.route_detail.config(text="No route found.")
            self.status.set(f"No route found from {start} to {destination}.")
            messagebox.showinfo("No route", f"No route found from {start} to {destination}.")
            return
        for index, row in enumerate(backend.routes_to_rows(routes)):
            minutes = "n/a" if row["travel_time_min"] is None else f"{row['travel_time_min']:.1f}"
            km = row["distance_km"]
            self.route_table.insert("", "end", iid=str(index), values=(
                row["route"], minutes, "n/a" if km is None else f"{km:.2f}",
                row["sites"], row["source"]))
        self.route_table.selection_set("0")
        self.status.set(f"{len(routes)} route(s) from {start} to {destination}.")

    def _on_routes_failed(self, error):
        self.find_button.config(state="normal")
        self.status.set("Routing error.")
        messagebox.showerror("Routing error", f"{type(error).__name__}: {error}")

    def on_route_selected(self, _event=None):
        selection = self.route_table.selection()
        if not selection:
            return
        index = int(selection[0])
        route = self.routes[index]
        self.route_detail.config(text="Path: " + " > ".join(str(s) for s in route["scats_sites"]))
        self.draw_map(selected=index)

    def on_swap(self):
        origin, destination = self.origin_var.get(), self.dest_var.get()
        self.origin_var.set(destination)
        self.dest_var.set(origin)

    def on_export(self):
        if not self.routes:
            messagebox.showwarning("Nothing to export", "Find routes first.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")],
                                            initialfile="routes.csv")
        if path:
            try:
                backend.export_routes_csv(self.routes, path)
            except OSError as error:
                messagebox.showerror("Export failed",
                                     f"Could not save the file:\n{error}\n\n"
                                     "If it is open in Excel, close it and try again.")
                return
            self.status.set(f"Saved {path}")

    def on_open_osm_map(self):
        path = backend.PROJECT_ROOT / self.config_data["paths"]["route_map_png"]
        if not path.exists():
            messagebox.showinfo("Map not found", f"{path} does not exist yet.")
            return
        if hasattr(os, "startfile"):
            os.startfile(path)
        else:
            webbrowser.open(path.as_uri())

    def draw_map(self, selected=None):
        """Draw the SCATS network on a dark canvas, with the chosen route highlighted."""
        ax = self.axes
        ax.clear()
        ax.set_facecolor(theme.FIELD)
        for spine in ax.spines.values():
            spine.set_color(theme.BORDER)
        ax.grid(color="#1B262B", linewidth=0.5, zorder=0)
        if self.graph is not None:
            for a, b in self.graph.edges:
                if a in self.sites and b in self.sites:
                    ax.plot([self.sites[a]["lon"], self.sites[b]["lon"]],
                            [self.sites[a]["lat"], self.sites[b]["lat"]],
                            color="#33474E", linewidth=0.9, zorder=1)
            ax.scatter([s["lon"] for s in self.sites.values()], [s["lat"] for s in self.sites.values()],
                       s=16, color="#6F9288", zorder=2)
            for site, info in self.sites.items():
                ax.annotate(str(site), (info["lon"], info["lat"]), fontsize=5.5,
                            xytext=(2, 2), textcoords="offset points", color="#7E988F")
        for index, route in enumerate(self.routes):
            points = [self.sites[s] for s in route["scats_sites"] if s in self.sites]
            chosen = index == selected
            ax.plot([p["lon"] for p in points], [p["lat"] for p in points],
                    color=theme.ROUTE_COLOURS[index % len(theme.ROUTE_COLOURS)],
                    linewidth=3.4 if chosen else 1.4, alpha=1 if chosen else 0.5,
                    zorder=5 if chosen else 3, label=f"Route {index + 1}",
                    solid_capstyle="round")
        start, destination = self.route_pair
        for site, colour, name in [(start, theme.VIVID, "Origin"), (destination, theme.DANGER, "Destination")]:
            if site in self.sites:
                ax.scatter(self.sites[site]["lon"], self.sites[site]["lat"], s=110, color=colour,
                           edgecolor=theme.BG, linewidth=1.5, zorder=6, label=name)
        if self.routes:
            legend = ax.legend(loc="upper left", fontsize=8, facecolor=theme.CARD,
                               edgecolor=theme.BORDER, labelcolor=theme.TEXT)
            legend.get_frame().set_linewidth(0.8)
        ax.set_title("SCATS network, Boroondara (coordinates as supplied)", fontsize=10,
                     color=theme.TEXT, pad=10)
        ax.set_xlabel("Longitude", fontsize=9, color=theme.MUTED)
        ax.set_ylabel("Latitude", fontsize=9, color=theme.MUTED)
        ax.tick_params(labelsize=8, colors=theme.MUTED)
        ax.set_aspect(1 / math.cos(math.radians(-37.8)))
        ax.ticklabel_format(useOffset=False, style="plain")
        self.map_canvas.draw_idle()

    # ----------------------------------------------------- algorithm tab
    def on_run_algorithms(self):
        try:
            start, destination = self._read_trip()
        except ValueError as error:
            messagebox.showerror("Invalid input", str(error))
            return
        self.algo_button.config(state="disabled")
        self.status.set(f"Running 7 algorithms from {start} to {destination}...")
        self.runner.run(lambda: backend.run_algorithms(start, destination),
                        self._on_algorithms_done, self._on_algorithms_failed)

    def _on_algorithms_done(self, rows):
        self.algo_button.config(state="normal")
        self.algorithm_rows = rows
        self.algo_table.delete(*self.algo_table.get_children())
        times = [r["travel_time_seconds"] for r in rows if r["travel_time_seconds"] is not None]
        fastest = min(times) if times else None
        for index, row in enumerate(rows):
            seconds = row["travel_time_seconds"]
            tags = ()
            if row["error"]:
                values = (row["algorithm"], "error", "-", "-", "-", "")
            elif not row["found"]:
                values = (row["algorithm"], "no path", "-", row["nodes_created"] or "-", row["runtime_ms"], "")
            else:
                is_best = seconds is not None and seconds == fastest
                tags = ("best",) if is_best else ()
                if is_best:
                    gap = "fastest"
                elif seconds is not None and fastest is not None:
                    gap = f"+{(seconds - fastest) / 60:.2f} min"
                else:
                    gap = ""
                values = (row["algorithm"], "n/a" if seconds is None else f"{seconds / 60:.2f}",
                          row["hops"], row["nodes_created"] if row["nodes_created"] is not None else "-",
                          row["runtime_ms"], gap)
            self.algo_table.insert("", "end", iid=str(index), values=values, tags=tags)
        self.status.set("Algorithm comparison finished.")

    def _on_algorithms_failed(self, error):
        self.algo_button.config(state="normal")
        self.status.set("Algorithm comparison failed.")
        messagebox.showerror("Algorithm error", f"{type(error).__name__}: {error}")

    def on_algorithm_selected(self, _event=None):
        selection = self.algo_table.selection()
        if not selection:
            return
        row = self.algorithm_rows[int(selection[0])]
        if row["error"]:
            text = f"{row['algorithm']} failed: {row['error']}"
        elif not row["found"]:
            text = f"{row['algorithm']} found no path."
        else:
            text = f"{row['algorithm']} path: " + " > ".join(str(s) for s in row["path"])
        self.algo_detail.config(text=text)

    # -------------------------------------------------------- model tab
    def _load_model_results(self):
        table = backend.read_comparison_table(self.config_data["paths"]["comparison_table"])
        self.model_table.delete(*self.model_table.get_children())
        if table is None:
            self.model_summary.config(text="comparison_table.csv not found in outputs/.")
        else:
            columns = list(table.columns)
            self.model_table["columns"] = columns
            for column in columns:
                self.model_table.heading(column, text=column)
                self.model_table.column(column, width=120, anchor="w")
            for _, row in table.iterrows():
                self.model_table.insert("", "end", values=[
                    round(v, 3) if isinstance(v, float) else v for v in row])
            self.model_summary.config(text=self._best_model_text(table))
        figures = backend.list_figures(self.config_data["paths"]["figures_dir"])
        self._figure_paths = {os.path.basename(p): p for p in figures}
        self.figure_box["values"] = list(self._figure_paths)
        if figures:
            self.figure_var.set(os.path.basename(figures[0]))
            self.on_figure_selected()

    @staticmethod
    def _best_model_text(table):
        """Name the model with the lowest MAE, if the table has a MAE column."""
        for column in table.columns:
            if str(column).strip().lower() == "mae":
                values = table[column].astype(float) if table[column].dtype != object else None
                if values is not None and len(values):
                    best = table.iloc[int(values.values.argmin())][table.columns[0]]
                    return f"Lowest MAE: {best}"
        return "Model comparison (from outputs/comparison_table.csv)"

    def on_figure_selected(self, _event=None):
        path = self._figure_paths.get(self.figure_var.get())
        if not path:
            return
        try:
            from PIL import Image, ImageTk
            image = Image.open(path)
            image.thumbnail((900, 430))
            self._figure_image = ImageTk.PhotoImage(image)
            self.figure_label.config(image=self._figure_image, text="")
        except Exception as error:
            self.figure_label.config(image="", text=f"Could not show {path}: {error}")

    # ------------------------------------------------------ settings tab
    def on_save_defaults(self):
        try:
            origin = backend.validate_site(self.default_origin.get(), self.sites)
            destination = backend.validate_site(self.default_dest.get(), self.sites)
            backend.validate_pair(origin, destination)
        except ValueError as error:
            messagebox.showerror("Invalid defaults", str(error))
            return
        typed_k = self.default_k.get().strip()
        count = backend.clamp_routes(typed_k)
        self.default_k.set(str(count))          # show the value actually saved

        self.config_data["gui"]["default_origin"] = origin
        self.config_data["gui"]["default_destination"] = destination
        self.config_data["routing"]["max_routes"] = count
        self.config_data["routing"]["use_traffic"] = self.default_traffic.get()
        try:
            backend.save_config(self.config_data)
        except OSError as error:
            messagebox.showerror("Could not save", str(error))
            return

        # apply to the Route Finder tab straight away (boxes hold just the number)
        self.origin_var.set(str(origin))
        self.dest_var.set(str(destination))
        self.k_var.set(str(count))
        self.traffic_var.set(self.default_traffic.get())

        note = ""
        if typed_k != str(count):
            note = f" (number of routes limited to 1-{backend.MAX_ROUTES})"
        self.status.set("Defaults saved and applied to Route Finder." + note)


def main():
    TbrgsApp().mainloop()


if __name__ == "__main__":
    main()