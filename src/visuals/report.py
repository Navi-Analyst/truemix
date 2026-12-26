"""
report.py: the visual check page. One HTML file with the standard charts and a
plain-English note on what to look for in each, so results can be judged by eye.

Reads only saved tables (model_predictions, model_results, response_curves,
model_fit, lift_tests) plus, for demo clients, the answer key. Only results made
from the current data and modelling window are shown.

Output: clients/<client>/results/visual_check_<target>.html (opens in your browser)
Run from the project folder:  python -m src.visuals.report [client] [target]
"""

import html
import json
import sys
import webbrowser

import pandas as pd
import plotly.io as pio

from src.core.errors import UserError
from src.core.paths import client_from_command_line, client_paths
from src.core.profiles import choose_target, modelling_window
from src.core.tables import data_version, load_table
from src.visuals import charts

NOTES = {
    "fit": "Does each model follow the real ups and downs (Black Friday, Christmas, sale weeks)? In the shaded "
           "hidden weeks, a model far from the black line can't be trusted. But two models that both fit well can "
           "still give very different ROIs, so a good fit is a minimum, not proof.",
    "avg": "Where are the diamonds (truth) and triangles (experiments) compared with the dots? A model whose range "
           "misses an experiment is contradicted by real evidence. Very wide bars mean the data can't pin that "
           "campaign down, whatever the dot says.",
    "next": "This is the chart budget decisions should use. Campaigns whose whole bar sits right of the dashed line "
            "can take more money; bars crossing the line are 'uncertain'. Note how high-average-ROI campaigns can "
            "still be poor places for the NEXT dollar.",
    "curves": "Do the shapes make sense to you? Brand search usually saturates early (flattens fast); awareness and "
              "video often need some spend before they work (an S-shape). A curve still rising steeply far beyond "
              "today's spend (dotted line) is suspicious, because the model has never seen that much spend.",
    "split": "Is the ads' total share believable for this business? Compare the Baseline bar (sales you'd have "
             "with no ads and no sale) with your experience: if a model's baseline is much bigger than you'd expect, "
             "it is taking credit away from the ads; if it's much smaller, the ads may be getting credit for seasonality "
             "or promotions. The Promotions bar shows whether sale effects are being separated from the ads.",
}


def build(client, target=None):
    target, target_info = choose_target(client, target)
    name = target_info["result_name"]
    current = data_version(client)
    fit = load_table(client, "model_fit")
    fit = fit[(fit["target"] == target) & (fit["data_version"] == current)]
    models = list(fit["model"])
    if not models:
        raise UserError(f"No models have been run on '{target}' with the current data. Run the models first.")

    keep = lambda t: t[(t["target"] == target) & t["model"].isin(models)]
    predictions = keep(load_table(client, "model_predictions"))
    results = keep(load_table(client, "model_results"))
    curves = keep(load_table(client, "response_curves"))
    try:
        lift = load_table(client, "lift_tests")
        lift = lift[lift["target"] == target]
    except FileNotFoundError:
        lift = None

    # The answer key only applies to the demo, on revenue, over the full period it was built for.
    truth_path = client_paths(client)["data"] / "_truth" / "truth.json"
    truth = None
    if truth_path.exists() and target == "revenue" and modelling_window(client) == (None, None):
        truth = json.loads(truth_path.read_text())

    figures = [("fit", charts.fit_chart(predictions, name))]
    if target_info["is_money"]:
        avg_truth = {c["campaign"]: c["true_roi"] for c in truth["campaigns"]} if truth else None
        next_truth = {c["campaign"]: c["true_mroi"] for c in truth["campaigns"]} if truth else None
        figures += [("avg", charts.roi_chart(results, "average", avg_truth, lift)),
                    ("next", charts.roi_chart(results, "next", next_truth))]
    true_fns = (charts.true_curves(truth["campaigns"], load_table(client, "ads_daily"),
                                   pd.DatetimeIndex(predictions["date"].drop_duplicates()))
                if truth else None)
    figures.append(("curves", charts.curves_chart(curves, results, true_fns, name)))
    if target_info["is_money"]:
        figures.append(("split", charts.split_chart(keep(load_table(client, "model_decomposition")), truth)))

    parts = []
    for i, (key, fig) in enumerate(figures):
        chart_html = pio.to_html(fig, full_html=False, include_plotlyjs="inline" if i == 0 else False,
                                 config={"displaylogo": False})
        parts.append(f'<section>{chart_html}<p class="note"><b>What to look for:</b> {html.escape(NOTES[key])}</p></section>')

    table = results[["model", "campaign", "roi", "roi_low", "roi_high", "mroi", "mroi_low", "mroi_high"]].round(2)
    window = f"{predictions['date'].min():%d %b %Y} to {predictions['date'].max():%d %b %Y}"
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Visual check: {html.escape(client)} ({html.escape(target)})</title>
<style>
  body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: #191919; background: #f9f9f9;
         margin: 0 auto; max-width: 1150px; padding: 24px; line-height: 1.45; }}
  section {{ background: #fff; border: 1px solid rgba(11,11,11,0.10); border-radius: 10px; padding: 12px 16px; margin: 18px 0; }}
  .note {{ color: #444; font-size: 14px; margin: 4px 4px 8px; }}
  table {{ border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }}
  th, td {{ border-bottom: 1px solid #e7e7e7; padding: 4px 10px; text-align: right; }}
  th:nth-child(-n+2), td:nth-child(-n+2) {{ text-align: left; }}
  .meta {{ color: #666; font-size: 14px; }}
</style></head><body>
<h1>Visual check: {html.escape(client)}</h1>
<p class="meta">Target: <b>{html.escape(target)}</b> &middot; window {window} &middot; models: {html.escape(", ".join(models))}
&middot; data version {current}{" &middot; demo answer key shown" if truth else ""}. Hover over any point for its numbers.</p>
{"".join(parts)}
<section><h3>The numbers behind the ROI charts</h3>
<p class="note">roi = average ROI; mroi = next-dollar (marginal) ROI; low/high = each model's range.</p>
{table.to_html(index=False, border=0)}</section>
</body></html>"""
    out = client_paths(client)["results"] / f"visual_check_{target}.html"
    out.write_text(page, encoding="utf-8")
    return out


if __name__ == "__main__":
    client = client_from_command_line()
    path = build(client, sys.argv[2] if len(sys.argv) > 2 else None)
    print(f"\nVisual check saved to: {path}")
    if "--no-open" not in sys.argv:
        webbrowser.open(path.as_uri())
