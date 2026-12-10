import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def rpc(proc, method, params=None, rid=1):
    request = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        request["params"] = params
    proc.stdin.write(json.dumps(request) + "\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())


def start_server():
    return subprocess.Popen(
        [sys.executable, "-m", "goldenbench.mcp_server"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        text=True, cwd=str(ROOT))


def test_mcp_initialize_and_tools_list():
    proc = start_server()
    try:
        resp = rpc(proc, "initialize", {"protocolVersion": "2024-11-05"})
        assert resp["result"]["serverInfo"]["name"] == "goldenbench"
        resp = rpc(proc, "tools/list", rid=2)
        names = [t["name"] for t in resp["result"]["tools"]]
        assert names == ["list_golden_cases", "get_case", "run_eval",
                         "get_failure_report", "get_eval_dashboard",
                         "run_multimodel_eval", "get_multimodel_report"]
        dashboard = [t for t in resp["result"]["tools"]
                     if t["name"] == "get_eval_dashboard"][0]
        assert dashboard["_meta"]["ui"]["resourceUri"] == "ui://goldenbench/summary"
    finally:
        proc.terminate()


def test_mcp_tool_calls():
    proc = start_server()
    try:
        rpc(proc, "initialize", {})
        resp = rpc(proc, "tools/call",
                   {"name": "list_golden_cases", "arguments": {}}, rid=2)
        payload = json.loads(resp["result"]["content"][0]["text"])
        assert payload["count"] == 31
        resp = rpc(proc, "tools/call",
                   {"name": "get_case", "arguments": {"case_id": "q1-blocked-tasks"}},
                   rid=3)
        case = json.loads(resp["result"]["content"][0]["text"])
        assert case["expected_kind"] == "answer"
        resp = rpc(proc, "tools/call",
                   {"name": "get_failure_report", "arguments": {}}, rid=4)
        report = json.loads(resp["result"]["content"][0]["text"])
        assert report["baseline"]["by_mode_counts"]["unsupported answer"] > 0
    finally:
        proc.terminate()


def test_mcp_app_resource():
    proc = start_server()
    try:
        rpc(proc, "initialize", {})
        resp = rpc(proc, "resources/list", rid=2)
        resources = resp["result"]["resources"]
        assert resources[0]["uri"] == "ui://goldenbench/summary"
        assert resources[0]["mimeType"] == "text/html;profile=mcp-app"
        resp = rpc(proc, "resources/read",
                   {"uri": "ui://goldenbench/summary"}, rid=3)
        html_text = resp["result"]["contents"][0]["text"]
        assert "goldenbench" in html_text
        assert "Regression gates" in html_text
    finally:
        proc.terminate()
