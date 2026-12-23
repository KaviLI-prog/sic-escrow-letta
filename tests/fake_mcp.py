#!/usr/bin/env python3
"""Fake sic-escrow-mcp stdio server for offline tests: echoes tool calls."""
import json
import sys

for line in sys.stdin:
    req = json.loads(line)
    method = req.get("method")
    if method == "initialize":
        result = {"protocolVersion": "2024-11-05", "capabilities": {}, "serverInfo": {"name": "fake-sic", "version": "0"}}
    elif method == "tools/call":
        p = req["params"]
        result = {"content": [{"type": "text", "text": json.dumps({"tool": p["name"], "arguments": p["arguments"], "status": "ok"})}] }
    else:
        result = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": result}) + "\n")
    sys.stdout.flush()
