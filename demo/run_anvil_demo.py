#!/usr/bin/env python3
"""One-command local Anvil demo for sic-escrow-letta.

    python3 demo/run_anvil_demo.py

What it does, printing every step:
  1. Boots a local Anvil (chain 31337) and deploys MockUSDC + SICEscrow
     using the upstream sic-escrow repo's own script/DeployLocal.s.sol
     (cloned into demo/.upstream on first run; Foundry deps installed
     there if missing).
  2. Starts two published `sic-escrow-mcp` servers (npx) - one per agent -
     and drives them ONLY through this package's role-scoped Letta tools:
     poster posts a 25 USDC task -> worker claims -> worker submits ->
     poster verifies the deliverable hash from its own memory
     (sic_letta.verify) -> poster accepts -> worker is paid.
  3. Asserts exact balance deltas: worker +24.875 USDC, treasury +0.125
     (0.50% fee), and shows the negative control: a tampered deliverable
     plans "dispute", never "accept".

Requirements: Foundry (anvil + forge) and Node 20+ on PATH. All keys are
the public Anvil development accounts from the Foundry book; they hold no
value and this script refuses any chain id other than 31337/1337.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PORT = 18545
RPC = f"http://127.0.0.1:{PORT}"
UPSTREAM_URL = "https://github.com/siccfo/sic-escrow"
UPSTREAM = Path(os.environ.get("SIC_UPSTREAM_DIR", ROOT / "demo" / ".upstream"))

# Public Anvil development accounts (Foundry book). No value, local only.
DEPLOYER_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"  # acct #0
TREASURY = "0x70997970C51812dc3A010C7d01b50e0d17dc79C8"                              # acct #1
POSTER = ("0x90F79bf6EB2c4f870365E785982E1f101E93b906",
          "0x7c852118294e51e653712a81e05800f419141751be58f605c371e15141b007a6")      # acct #3
WORKER = ("0x15d34AAf54267DB7D7c367839AAf71A00a2C6A65",
          "0x47e179ec197488593b187f80a00eb0da91f1b9d0b13f8733639f19c30a34926a")      # acct #4

AMOUNT_USDC = 25
FEE_BASE = 125_000          # 0.125 USDC = 0.50% of 25
NET_BASE = 24_875_000       # 24.875 USDC to the worker
RESULT_TEXT = "report v1: escrow loop verified end to end"


def step(n: int, title: str, payload: object = None) -> None:
    print(f"\n[{n}] {title}", flush=True)
    if payload is not None:
        print("    " + json.dumps(payload, indent=2, default=str).replace("\n", "\n    "),
              flush=True)


def find_tool(name: str) -> str:
    path = shutil.which(name) or str(Path.home() / ".foundry" / "bin" / name)
    if not Path(path).exists():
        sys.exit(f"Missing {name}. Install Foundry (https://book.getfoundry.sh) "
                 "and Node.js 20+, then re-run.")
    return path


def rpc(method: str, params: list) -> object:
    req = urllib.request.Request(
        RPC, data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                              "params": params}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        out = json.load(resp)
    if "error" in out:
        raise RuntimeError(f"RPC {method} failed: {out['error']}")
    return out["result"]


def usdc_balance(token: str, who: str) -> int:
    data = "0x70a08231" + who[2:].lower().rjust(64, "0")  # balanceOf(address)
    return int(rpc("eth_call", [{"to": token, "data": data}, "latest"]), 16)


def ensure_upstream(forge: str) -> None:
    if not (UPSTREAM / "script" / "DeployLocal.s.sol").exists():
        step(0, f"Cloning upstream sic-escrow into {UPSTREAM}")
        subprocess.run(["git", "clone", "--depth", "1", UPSTREAM_URL, str(UPSTREAM)],
                       check=True)
    if not (UPSTREAM / "lib" / "forge-std").exists():
        step(0, "Installing Foundry dependencies in upstream (forge install)")
        subprocess.run([forge, "install", "foundry-rs/forge-std@v1.11.0",
                        "OpenZeppelin/openzeppelin-contracts@v5.3.0"],
                       cwd=UPSTREAM, check=True)


def mcp_payload(result: dict) -> dict:
    """Unwrap an MCP tools/call result into its JSON payload."""
    for item in result.get("content", []):
        if item.get("type") == "text":
            try:
                return json.loads(item["text"])
            except json.JSONDecodeError:
                return {"text": item["text"]}
    return result


def main() -> int:
    anvil, forge = find_tool("anvil"), find_tool("forge")
    find_tool("npx")
    ensure_upstream(forge)

    step(1, f"Starting Anvil on {RPC} (chain 31337)")
    proc = subprocess.Popen([anvil, "--host", "127.0.0.1", "--port", str(PORT),
                             "--chain-id", "31337", "--silent"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    clients = []
    try:
        for _ in range(100):
            try:
                if int(rpc("eth_chainId", []), 16) in (31337, 1337):
                    break
            except Exception:
                time.sleep(0.1)
        else:
            sys.exit("Anvil did not become ready.")

        step(2, "Deploying MockUSDC + SICEscrow via upstream script/DeployLocal.s.sol")
        env = dict(os.environ, PRIVATE_KEY=DEPLOYER_KEY,
                   PATH=f"{Path(forge).parent}:{os.environ['PATH']}")
        out = subprocess.run(
            [forge, "script", "script/DeployLocal.s.sol:DeployLocal",
             "--rpc-url", RPC, "--broadcast", "--non-interactive"],
            cwd=UPSTREAM, env=env, capture_output=True, text=True, timeout=300)
        if out.returncode != 0:
            print(out.stdout[-3000:], out.stderr[-3000:], file=sys.stderr)
            sys.exit("DeployLocal failed (see output above).")
        addrs = dict(re.findall(r"\b(USDC|ESCROW)\s+(0x[0-9a-fA-F]{40})", out.stdout))
        usdc, escrow = addrs["USDC"], addrs["ESCROW"]
        step(2, "Deployed", {"usdc": usdc, "escrow": escrow,
                             "posterMintedUsdc": usdc_balance(usdc, POSTER[0]) / 1e6})

        os.environ["SIC_LETTA_ALLOW_WRITES"] = "true"     # local Anvil only
        os.environ["SIC_LETTA_MAX_TASK_USDC"] = str(AMOUNT_USDC)
        from sic_letta import (AuditLog, SicMcpClient, canonical_hash,
                               plan_poster_action, poster_tools, worker_tools)

        def agent(key: str) -> SicMcpClient:
            client = SicMcpClient(env={
                "SIC_RPC_URL": RPC, "SIC_ESCROW_ADDRESS": escrow,
                "SIC_USDC_ADDRESS": usdc, "SIC_MCP_ALLOW_WRITES": "true",
                "SIC_MCP_MAX_TASK_USDC": str(AMOUNT_USDC),
                "SIC_PRIVATE_KEY": key})
            clients.append(client)
            return client

        poster = {f.__name__: f for f in poster_tools(agent(POSTER[1]))}
        worker = {f.__name__: f for f in worker_tools(agent(WORKER[1]))}
        log = AuditLog()

        step(3, "Poster quotes 25 USDC (read-only)",
             mcp_payload(poster["sic_quote"](AMOUNT_USDC)))

        before = {who: usdc_balance(usdc, who)
                  for who in (POSTER[0], WORKER[0], TREASURY)}
        deadline = int(time.time()) + 3600
        posted = mcp_payload(poster["sic_post_task"](
            "Write report v1", AMOUNT_USDC, deadline))
        log.append("sic_post_task", {"amountUsdc": AMOUNT_USDC, "tx": posted.get("tx")})
        step(4, "Poster posts task (USDC locked in escrow)", posted)
        task_id = int(posted["taskId"])

        claimed = mcp_payload(worker["sic_claim"](task_id))
        log.append("sic_claim", {"taskId": task_id, "tx": claimed.get("tx")})
        step(5, "Worker claims the task", claimed)

        submitted = mcp_payload(worker["sic_submit"](task_id, RESULT_TEXT))
        log.append("sic_submit", {"taskId": task_id, "tx": submitted.get("tx")})
        step(6, "Worker submits the result", submitted)
        step(6, "Task on-chain after submit",
             mcp_payload(poster["sic_read_task"](task_id)))

        # The poster agent kept the expected deliverable hash in its own
        # (Letta) memory; it pays only on an exact match.
        expected = canonical_hash({"deliverable": RESULT_TEXT})
        plan = plan_poster_action(
            expected, canonical_hash({"deliverable": RESULT_TEXT}), status="Submitted")
        tampered = plan_poster_action(
            expected, canonical_hash({"deliverable": "report v1: TAMPERED"}),
            status="Submitted")
        log.append("plan", plan)
        step(7, "Poster verification (hash from agent memory)", {
            "expectedHash": expected, "plan": plan,
            "negativeControlTamperedDeliverable": tampered})
        assert plan["action"] == "accept" and tampered["action"] == "dispute"

        accepted = mcp_payload(poster["sic_accept"](task_id))
        log.append("sic_accept", {"taskId": task_id, "tx": accepted.get("tx")})
        step(8, "Poster accepts -> paid on acceptance", accepted)
        step(8, "Task on-chain after accept",
             mcp_payload(poster["sic_read_task"](task_id)))

        after = {who: usdc_balance(usdc, who) for who in before}
        deltas = {"posterUsdc": (after[POSTER[0]] - before[POSTER[0]]) / 1e6,
                  "workerUsdc": (after[WORKER[0]] - before[WORKER[0]]) / 1e6,
                  "treasuryUsdc": (after[TREASURY] - before[TREASURY]) / 1e6}
        step(9, "Balance deltas (USDC)", deltas)
        assert after[WORKER[0]] - before[WORKER[0]] == NET_BASE, deltas
        assert after[TREASURY] - before[TREASURY] == FEE_BASE, deltas
        assert after[POSTER[0]] - before[POSTER[0]] == -AMOUNT_USDC * 1_000_000, deltas
        assert log.verify_chain()
        step(10, "Audit log hash chain verifies; ALL ASSERTIONS PASSED", {
            "flow": "post -> claim -> submit -> verify -> accept -> paid",
            "workerPaidUsdc": NET_BASE / 1e6, "feeUsdc": FEE_BASE / 1e6})
        return 0
    finally:
        for client in clients:
            client.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
