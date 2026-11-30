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
from gui.theme import Card, RoundedButton, ScrollFrame, field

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
    def _build_ui(self):
        header = ttk.Frame(self, padding=(22, 16, 22, 6))
        header.pack(fill="x")
        ttk.Label(header, text="TBRGS", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text="  Boroondara traffic-based route guidance",
                  style="Subtitle.TLabel").pack(side="left", pady=(10, 0))

        ttk.Label(self, textvariable=self.status, style="Status.TLabel", anchor="w",
                  padding=(22, 8)).pack(fill="x", side="bottom")

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=16, pady=(4, 10))
        tabs = {}
        for key, title in [("route", "Route Finder"), ("algo", "Algorithm Comparison"),
                           ("model", "Model Results"), ("settings", "Settings")]:
            page = ttk.Frame(notebook)
            notebook.add(page, text=title)
            scroller = ScrollFrame(page)
            scroller.pack(fill="both", expand=True)
            tabs[key] = scroller.body
        self._build_route_tab(tabs["route"])
        self._build_algorithm_tab(tabs["algo"])
        self._build_model_tab(tabs["model"])
        self._build_settings_tab(tabs["settings"])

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
        origin_field = field(body)
        origin_field.grid(row=2, column=0, columnspan=2, sticky="we", pady=(2, 8))
        self.origin_box = ttk.Combobox(origin_field.body, textvariable=self.origin_var,
                                       width=34, style="Flat.TCombobox")
        self.origin_box.pack(fill="x")

        ttk.Label(body, text="Destination (SCATS site)", style="CardMuted.TLabel").grid(
            row=3, column=0, columnspan=2, sticky="w")
        self.dest_var = tk.StringVar()
        dest_field = field(body)
        dest_field.grid(row=4, column=0, columnspan=2, sticky="we", pady=(2, 8))
        self.dest_box = ttk.Combobox(dest_field.body, textvariable=self.dest_var,
                                     width=34, style="Flat.TCombobox")
        self.dest_box.pack(fill="x")

        self.traffic_var = tk.BooleanVar(value=self.config_data["routing"]["use_traffic"])
        ttk.Radiobutton(body, text="Traffic-aware", variable=self.traffic_var, value=True,
                        style="Card.TRadiobutton").grid(row=5, column=0, sticky="w", pady=4)
        ttk.Radiobutton(body, text="Distance only", variable=self.traffic_var, value=False,
                        style="Card.TRadiobutton").grid(row=5, column=1, sticky="w", pady=4)

        ttk.Label(body, text="Number of routes (1-5)", style="Card.TLabel").grid(
            row=6, column=0, sticky="w", pady=(4, 0))
        self.k_var = tk.StringVar(value=str(self.config_data["routing"]["max_routes"]))
        k_field = field(body)
        k_field.grid(row=6, column=1, sticky="w", pady=(4, 0))
        ttk.Spinbox(k_field.body, from_=1, to=5, width=4, textvariable=self.k_var,
                    style="Flat.TSpinbox").pack()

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
        for row, (label, variable) in enumerate([("Default origin", self.default_origin),
                                                 ("Default destination", self.default_dest),
                                                 ("Default number of routes", self.default_k)], start=1):
            ttk.Label(body, text=label, style="Card.TLabel").grid(row=row, column=0, sticky="w", pady=4)
            entry_field = field(body)
            entry_field.grid(row=row, column=1, padx=14, pady=4, sticky="w")
            ttk.Entry(entry_field.body, textvariable=variable, width=12,
                      style="Flat.TEntry").pack()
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
        labels = [backend.site_label(site, self.sites) for site in sorted(self.sites)]
        self.origin_box["values"] = labels
        self.dest_box["values"] = labels
        for variable, key in [(self.origin_var, "default_origin"), (self.dest_var, "default_destination")]:
            site = int(self.config_data["gui"][key])
            variable.set(backend.site_label(site, self.sites))
        self.draw_map()
        self.status.set(f"Ready. {len(self.sites)} SCATS sites loaded.")

    def _on_network_failed(self, error):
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

        # apply to the Route Finder tab straight away
        self.origin_var.set(backend.site_label(origin, self.sites))
        self.dest_var.set(backend.site_label(destination, self.sites))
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