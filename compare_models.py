# Compares all traffic prediction models and makes the tables and graphs for the report.
# Author: Falaq Nadeem
# Run: python compare_models.py   (after gru_model.py and run_seeds.py)
#
# Reads each model's predictions on the test days (Oct 25-31). If a model has no
# predictions CSV yet but has a saved .keras model, the predictions are made here.
# Adding a new model (e.g. Random Forest) = one new line in MODELS.

import os

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")                    
import matplotlib.pyplot as plt          

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
from tensorflow import keras             

from data_processing import prepare_dataset        
from lstm_model import evaluate, predict_flow      

MODELS = {
    "LSTM": ("outputs/lstm_predictions.csv", "outputs/lstm_model.keras", "#eb6834"),
    "GRU": ("outputs/gru_predictions.csv", "outputs/gru_model.keras", "#2a78d6"),
        "Random Forest": ("outputs/random_forest_predictions.csv", None, "#1baf7a"),   # Angela's model   
}
BASELINE_COLOUR = "#8a8a85"     
ACTUAL_COLOUR = "#2b2b2b"       
SEED_RESULTS = "outputs/seed_results.csv"
FIG_DIR = "outputs/figures"
TABLE_PATH = "outputs/comparison_table.csv"
SITE_TABLE_PATH = "outputs/error_per_site.csv"


def load_predictions(name, csv_path, keras_path, data, y_true):
    # use the saved CSV if it exists, otherwise predict with the saved model
    if os.path.exists(csv_path):
        df = pd.read_csv(csv_path)
        # accept both column styles: (site, true, pred) and (SCATS, Actual, Predicted)
        df = df.rename(columns={"SCATS": "site", "Actual": "true", "Predicted": "pred"})
        if len(df) != len(y_true):
            print(f"  {name}: CSV has {len(df)} rows but test set has {len(y_true)}, skipped")
            return None
        # check the rows are in the same order as our test set by comparing the real flows
        gap = np.max(np.abs(df["true"].to_numpy() - y_true))
        if gap > 0.5:
            print(f"  {name}: real values don't line up with the test set "
                  f"(max difference {gap:.1f}), skipped")
            return None
        return df["pred"].to_numpy()
    if keras_path and os.path.exists(keras_path):
        print(f"  {name}: no CSV found, predicting with {keras_path}")
        model = keras.models.load_model(keras_path)
        pred = predict_flow(model, data, data.X_test, data.site_test)
        pd.DataFrame({"site": data.site_test, "true": y_true, "pred": pred}).to_csv(csv_path, index=False)
        return pred
    print(f"  {name}: no predictions yet, skipped")
    return None

def style(ax, title, ylabel, xlabel=None):
   
    ax.set_title(title, loc="left", fontsize=12)
    ax.set_ylabel(ylabel)
    if xlabel:
        ax.set_xlabel(xlabel)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#e5e5e5", linewidth=0.8)
    ax.set_axisbelow(True)


def save(fig, filename):
    fig.tight_layout()
    fig.savefig(os.path.join(FIG_DIR, filename), dpi=200)
    plt.close(fig)
    print(f"  saved {filename}")


if __name__ == "__main__":
    os.makedirs(FIG_DIR, exist_ok=True)
    data = prepare_dataset()
    y_true = data.inverse_transform(data.y_test, data.site_test)
    y_naive = data.inverse_transform(data.X_test[:, -1, 0], data.site_test)
    sites = np.asarray(data.site_test)

    print("Loading predictions:")
    preds, colours = {}, {}
    for name, (csv_path, keras_path, colour) in MODELS.items():
        p = load_predictions(name, csv_path, keras_path, data, y_true)
        if p is not None:
            preds[name], colours[name] = p, colour
    preds["Baseline (last value)"] = y_naive
    colours["Baseline (last value)"] = BASELINE_COLOUR

    #Table 1: overall scores + improvement over the baseline 
    base_mae = evaluate(y_true, y_naive)["MAE"]
    rows = []
    for name, p in preds.items():
        s = evaluate(y_true, p)
        s["Better than baseline (%)"] = round((base_mae - s["MAE"]) / base_mae * 100, 1)
        rows.append({"Model": name, **{k: round(v, 3) for k, v in s.items()}})
    table = pd.DataFrame(rows)
    table.to_csv(TABLE_PATH, index=False)
    print("\nOverall scores on the test days:\n", table.to_string(index=False))

    print("\nMaking graphs:")
    names = list(preds)

    #Figure 1: MAE and RMSE per model (two separate charts, one scale each) 
    for metric, unit in [("MAE", "vehicles per 15 min"), ("RMSE", "vehicles per 15 min")]:
        fig, ax = plt.subplots(figsize=(7, 4))
        vals = table.set_index("Model").loc[names, metric]
        bars = ax.bar(names, vals, color=[colours[n] for n in names], width=0.6)
        ax.bar_label(bars, fmt="%.1f", padding=3, fontsize=9)
        style(ax, f"{metric} on the test days (lower is better)", unit)
        save(fig, f"fig_{metric.lower()}_by_model.png")

    #Figure 2: MAE across the 5 seeds (shows how stable each model is) 
    if os.path.exists(SEED_RESULTS):
        seeds = pd.read_csv(SEED_RESULTS)
        order = [m for m in ["LSTM", "GRU"] if m in seeds["model"].unique()]
        fig, ax = plt.subplots(figsize=(6, 4))
        for i, m in enumerate(order):
            vals = seeds.loc[seeds["model"] == m, "MAE"]
            ax.scatter(np.full(len(vals), i), vals, s=60, color=colours.get(m, "#555"),
                       edgecolor="white", linewidth=2, zorder=3)
            ax.hlines(vals.mean(), i - 0.25, i + 0.25, color=ACTUAL_COLOUR, linewidth=2)
        ax.axhline(base_mae, color=BASELINE_COLOUR, linestyle="--", linewidth=1.5)
        ax.text(len(order) - 0.6, base_mae, " baseline", va="bottom", color="#555", fontsize=9)
        ax.set_xticks(range(len(order)), order)
        ax.set_xlim(-0.6, len(order) - 0.4)
        style(ax, "MAE over 5 random seeds (dot = one run, line = mean)", "vehicles per 15 min")
        save(fig, "fig_seed_stability.png")

    #Figure 3: predicted vs real traffic at the busiest site, first 2 test days 
    busiest = pd.Series(y_true).groupby(sites).mean().idxmax()
    idx = np.where(sites == busiest)[0][:192]          # 192 x 15 min = 2 days
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(y_true[idx], color=ACTUAL_COLOUR, linewidth=2, label="Actual")
    for n in names:
        if n.startswith("Baseline"):
            continue
        ax.plot(preds[n][idx], color=colours[n], linewidth=1.5, label=n)
    ax.set_xticks(range(0, len(idx), 16), [f"{h // 4}h" for h in range(0, len(idx), 16)])
    ax.legend(frameon=False, ncol=4, loc="upper left")
    style(ax, f"Predicted vs actual flow, site {busiest} (first 2 test days)",
          "vehicles per 15 min", "hours from the start of the test period")
    save(fig, "fig_pred_vs_actual.png")

    #Figure 4: error per site (are some intersections harder?) 
    per_site = pd.DataFrame({n: pd.Series(np.abs(y_true - p)).groupby(sites).mean()
                             for n, p in preds.items()})
    per_site.round(2).to_csv(SITE_TABLE_PATH)
    first_model = names[0]
    per_site = per_site.sort_values(first_model)
    fig, ax = plt.subplots(figsize=(11, 4.5))
    x = np.arange(len(per_site))
    for n in names:
        ax.plot(x, per_site[n], marker="o", markersize=4, linewidth=1.5, color=colours[n], label=n)
    ax.set_xticks(x, per_site.index.astype(str), rotation=90, fontsize=7)
    ax.legend(frameon=False, ncol=4, loc="upper left")
    style(ax, f"MAE per SCATS site (sorted by {first_model} error)", "vehicles per 15 min", "SCATS site")
    save(fig, "fig_error_per_site.png")

    #Figure 5: error by hour of day (only if timestamps are available) 
    t_test = getattr(data, "t_test", None)
    if t_test is not None:
        hours = pd.to_datetime(pd.Series(t_test)).dt.hour.to_numpy()
        fig, ax = plt.subplots(figsize=(9, 4))
        for n in names:
            by_hour = pd.Series(np.abs(y_true - preds[n])).groupby(hours).mean()
            ax.plot(by_hour.index, by_hour.values, marker="o", markersize=4,
                    linewidth=1.5, color=colours[n], label=n)
        ax.set_xticks(range(0, 24, 2))
        ax.legend(frameon=False, ncol=4, loc="upper left")
        style(ax, "MAE by hour of day (are peak hours harder?)", "vehicles per 15 min", "hour of day")
        save(fig, "fig_error_by_hour.png")
    else:
        print("  skipped error-by-hour graph: data has no timestamps (ask Nahan to add t_test)")

    print(f"\nDone. Tables in outputs/, graphs in {FIG_DIR}/")