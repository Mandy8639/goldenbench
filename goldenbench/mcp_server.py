"""Minimal MCP server for goldenbench (JSON-RPC 2.0 over stdio).

Implemented with the standard library only, following the Model Context
Protocol shape: initialize, tools/list, tools/call, resources/list,
resources/read. It exposes the workbench as tools and serves an MCP App
(a ui:// HTML resource, linked from the get_eval_dashboard tool via
_meta.ui.resourceUri) that renders the eval summary.

Tools:
  list_golden_cases   the frozen golden cases (id, expected kind, turns)
  get_case            one case in full, by id
  run_eval            run the frozen eval and return the summary
  get_failure_report  failures grouped by mode and fix layer, per system
  get_eval_dashboard  summary payload for the MCP App
  run_multimodel_eval run the multi-model zero-retention eval
  get_multimodel_report  per-model scores, consistency and gates only

Run: python -m goldenbench.mcp_server
"""
import json
import sys
from pathlib import Path

from .app_html import render_app_html
from .evaluate import RESULTS_PATH, run_eval, verify_hashes
from .multimodel import MM_RESULTS_PATH, run_multimodel_eval

ROOT = Path(__file__).resolve().parent.parent
CASES_PATH = ROOT / "eval" / "cases.json"
APP_URI = "ui://goldenbench/summary"
PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {"name": "list_golden_cases",
     "description": "List the frozen golden cases (id, expected kind, turn count).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "get_case",
     "description": "Get one golden case in full by id.",
     "inputSchema": {"type": "object",
                     "properties": {"case_id": {"type": "string"}},
                     "required": ["case_id"]}},
    {"name": "run_eval",
     "description": "Run the frozen eval (hash-verified) and return metrics, gates, calibration.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "get_failure_report",
     "description": "Failure report grouped by failure mode and fix layer for both systems.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "get_eval_dashboard",
     "description": "Eval summary rendered by the goldenbench MCP App (ui://goldenbench/summary).",
     "inputSchema": {"type": "object", "properties": {}},
     "_meta": {"ui": {"resourceUri": APP_URI}}},
    {"name": "run_multimodel_eval",
     "description": "Run the multi-model zero-retention eval (hash-verified, simulated models) and return per-model metrics, consistency, gates and the zero-retention proof status. No prompt or output text is returned.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "get_multimodel_report",
     "description": "Per-model aggregate scores, consistency and per-model gates from the last multi-model run. Contains no prompt or output text.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def _load_cases():
    return json.loads(CASES_PATH.read_text())["cases"]


def _load_results():
    if RESULTS_PATH.exists():
        return json.loads(RESULTS_PATH.read_text())
    return run_eval()


def call_tool(name, arguments):
    if name == "list_golden_cases":
        verify_hashes()
        cases = [{"id": c["id"], "expected_kind": c["expected_kind"],
                  "turns": len(c["turns"]), "should_refuse": c["should_refuse"]}
                 for c in _load_cases()]
        return {"cases": cases, "count": len(cases)}
    if name == "get_case":
        for c in _load_cases():
            if c["id"] == arguments.get("case_id"):
                return c
        raise KeyError("unknown case_id: %s" % arguments.get("case_id"))
    if name == "run_eval":
        return run_eval()
    if name == "get_failure_report":
        result = _load_results()
        return {sys_name: data["failures"]
                for sys_name, data in result["systems"].items()}
    if name == "get_eval_dashboard":
        result = _load_results()
        return {"app_uri": APP_URI,
                "dataset": result["dataset"],
                "gates": result["gates"],
                "metrics": {s: d["metrics"] for s, d in result["systems"].items()}}
    if name == "run_multimodel_eval":
        result = run_multimodel_eval()
        return {"dataset": result["dataset"], "models": result["models"],
                "consistency": result["consistency"],
                "zero_retention": result["zero_retention"],
                "gates_all_pass": result["gates_all_pass"]}
    if name == "get_multimodel_report":
        if MM_RESULTS_PATH.exists():
            result = json.loads(MM_RESULTS_PATH.read_text())
        else:
            result = run_multimodel_eval()
        return {"dataset": result["dataset"], "models": result["models"],
                "consistency": result["consistency"],
                "zero_retention": result["zero_retention"],
                "gates_all_pass": result["gates_all_pass"]}
    raise KeyError("unknown tool: %s" % name)


def handle(request):
    """Handle one JSON-RPC request dict; return a response dict or None."""
    method = request.get("method")
    rid = request.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "goldenbench", "version": "0.1.0"}}}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = request.get("params", {})
        try:
            payload = call_tool(params.get("name"), params.get("arguments", {}))
            return {"jsonrpc": "2.0", "id": rid, "result": {"content": [
                {"type": "text", "text": json.dumps(payload, indent=2)}]}}
        except Exception as exc:  # surfaced as a tool error, not a crash
            return {"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": "error: %s" % exc}],
                "isError": True}}
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"resources": [
            {"uri": APP_URI, "name": "goldenbench eval summary",
             "mimeType": "text/html;profile=mcp-app"}]}}
    if method == "resources/read":
        uri = request.get("params", {}).get("uri")
        if uri == APP_URI:
            return {"jsonrpc": "2.0", "id": rid, "result": {"contents": [
                {"uri": APP_URI, "mimeType": "text/html;profile=mcp-app",
                 "text": render_app_html(_load_results())}]}}
        return {"jsonrpc": "2.0", "id": rid,
                "error": {"code": -32002, "message": "unknown resource: %s" % uri}}
    return {"jsonrpc": "2.0", "id": rid,
            "error": {"code": -32601, "message": "method not found: %s" % method}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle(request)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
