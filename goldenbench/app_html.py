"""The MCP App: a self-contained HTML summary of the frozen eval.

Served by the MCP server as the ui://goldenbench/summary resource and
linked from the get_eval_dashboard tool via _meta.ui.resourceUri, which
is the MCP Apps pattern: a tool whose result is rendered by an HTML app
the server itself provides. Data is baked in from results/latest.json at
render time; the page has no external dependencies.
"""
import html
import json


def render_app_html(result):
    systems = result["systems"]
    orch = systems["orchestrated"]["metrics"]
    base = systems["baseline"]["metrics"]
    metric_names = ["task_success", "groundedness", "tool_choice",
                    "chart_schema", "refusal", "budget"]
    rows = "".join(
        "<tr><td>%s</td><td>%.4f</td><td>%.4f</td></tr>" % (name, orch[name], base[name])
        for name in metric_names)
    gates = "".join(
        "<li>%s: <strong>%s</strong> (%.4f vs %.2f)</li>"
        % (name, g["status"], g["value"], g["threshold"])
        for name, g in result["gates"].items())
    modes = result["systems"]["baseline"]["failures"]["by_mode_counts"]
    mode_rows = "".join(
        "<tr><td>%s</td><td>%d</td></tr>" % (html.escape(m), c)
        for m, c in modes.items())
    payload = html.escape(json.dumps(result["dataset"]))
    return """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>goldenbench eval summary</title>
<style>
body{font-family:system-ui,sans-serif;margin:16px;color:#1a1a1a;background:#fff}
table{border-collapse:collapse;margin:8px 0}
td,th{border:1px solid #ccc;padding:4px 10px;text-align:left}
h1{font-size:18px} h2{font-size:15px;margin-top:18px}
</style></head><body>
<h1>goldenbench: frozen eval summary</h1>
<p>Dataset: %s</p>
<h2>Orchestrated vs naive baseline</h2>
<table><tr><th>Metric</th><th>Orchestrated</th><th>Baseline</th></tr>%s</table>
<h2>Regression gates (orchestrated)</h2>
<ul>%s</ul>
<h2>Baseline failure modes (case counts)</h2>
<table><tr><th>Failure mode</th><th>Cases</th></tr>%s</table>
</body></html>""" % (payload, rows, gates, mode_rows)
