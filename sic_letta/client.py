"""Zero-dependency stdio JSON-RPC client for the published sic-escrow-mcp server.

Safety model (enforced here, before anything reaches the MCP server):
- Writes are OFF unless SIC_LETTA_ALLOW_WRITES=true. Read tools always work.
- A per-task USDC cap (SIC_LETTA_MAX_TASK_USDC, default 5) is checked locally
  for sic_post_task amounts, on top of the server's own SIC_MCP_MAX_TASK_USDC.
- Base mainnet (chain 8453 in SIC_RPC_URL / SIC_MAINNET) is refused unless
  SIC_MAINNET=true is set explicitly, mirroring the server's own gate.
- Private keys are never read, stored, logged, or returned by this package;
  SIC_PRIVATE_KEY, if present, is only passed through the child env.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading

READ_TOOLS = {"sic_config", "sic_quote", "sic_list_tasks", "sic_read_task", "sic_preview_resolve"}
WRITE_TOOLS = {
    "sic_post_task", "sic_assign_worker", "sic_claim", "sic_submit",
    "sic_accept", "sic_dispute", "sic_refund", "sic_cancel",
    "sic_finalize", "sic_resolve",
}


class SafetyError(RuntimeError):
    """Raised when a call is blocked by the local safety gates."""


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


class SicMcpClient:
    """One sic-escrow-mcp child process, spoken to over stdio JSON-RPC 2.0."""

    def __init__(self, command: list[str] | None = None, env: dict | None = None):
        self.command = command or ["npx", "-y", "sic-escrow-mcp"]
        child_env = dict(os.environ)
        if env:
            child_env.update(env)
        # Never let the child broadcast unless the operator opted in here too.
        if not _env_flag("SIC_LETTA_ALLOW_WRITES"):
            child_env["SIC_MCP_ALLOW_WRITES"] = "false"
        self._proc = subprocess.Popen(
            self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, env=child_env,
        )
        self._id = 0
        self._lock = threading.Lock()
        self._initialize()

    # -- transport -------------------------------------------------------
    def _rpc(self, method: str, params: dict | None = None) -> dict:
        with self._lock:
            self._id += 1
            req = {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}}
            assert self._proc.stdin and self._proc.stdout
            self._proc.stdin.write(json.dumps(req) + "\n")
            self._proc.stdin.flush()
            line = self._proc.stdout.readline()
            if not line:
                raise RuntimeError("sic-escrow-mcp closed stdout unexpectedly")
            resp = json.loads(line)
            if "error" in resp:
                raise RuntimeError(f"MCP error: {resp['error']}")
            return resp.get("result", {})

    def _initialize(self) -> None:
        self._rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "sic-letta", "version": "0.1.0"},
        })

    # -- safety gates ----------------------------------------------------
    def _check(self, tool: str, arguments: dict) -> None:
        if tool in WRITE_TOOLS and not _env_flag("SIC_LETTA_ALLOW_WRITES"):
            raise SafetyError(
                f"{tool} is a write tool and writes are off. "
                "Set SIC_LETTA_ALLOW_WRITES=true to enable (dry-run is the default)."
            )
        if tool == "sic_post_task":
            cap = float(os.environ.get("SIC_LETTA_MAX_TASK_USDC", "5"))
            amount = arguments.get("amountUsdc", arguments.get("amount"))
            if amount is not None and float(amount) > cap:
                raise SafetyError(
                    f"Refusing task of {amount} USDC: SIC_LETTA_MAX_TASK_USDC is {cap}."
                )
        rpc = os.environ.get("SIC_RPC_URL", "")
        if ("mainnet.base.org" in rpc or _env_flag("SIC_MAINNET")) and not _env_flag("SIC_MAINNET"):
            raise SafetyError("Refusing Base mainnet: set SIC_MAINNET=true explicitly to opt in.")

    # -- public API ------------------------------------------------------
    def call(self, tool: str, arguments: dict | None = None) -> dict:
        arguments = arguments or {}
        self._check(tool, arguments)
        result = self._rpc("tools/call", {"name": tool, "arguments": arguments})
        return result

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
