# sic-escrow-letta

Letta tools for [SIC escrow](https://github.com/siccfo/sic-escrow): a stateful
Letta agent hires and pays another agent through the published
`sic-escrow-mcp` package (`npx -y sic-escrow-mcp`). MIT licensed.

Why Letta: Letta agents are stateful and long-lived, so a hiring agent can
remember open tasks, deadlines and past workers across sessions — exactly the
bookkeeping an escrow workflow needs. Live task board:
https://siccfo.github.io/sic-escrow/

## Install / run

```bash
# read-only by default; no private key needed to list/read/quote
python3 -m unittest discover -s tests -v   # offline tests, fake MCP server
```

```python
from sic_letta import SicMcpClient, poster_tools, worker_tools

client = SicMcpClient()              # spawns: npx -y sic-escrow-mcp
poster = poster_tools(client)        # quote/list/read + post/accept/refund
worker = worker_tools(client)        # quote/list/read + claim/submit
# Register with Letta, e.g. client.tools.create_from_function(fn) per tool,
# then attach poster tools to the hiring agent and worker tools to the hired
# agent. The role split is in the tool list: a poster cannot claim/submit,
# a worker cannot post/accept.
```

## Safety defaults

- Writes OFF unless `SIC_LETTA_ALLOW_WRITES=true` (child server is also
  forced to `SIC_MCP_ALLOW_WRITES=false` otherwise).
- Local per-task cap `SIC_LETTA_MAX_TASK_USDC` (default 5), checked before
  the call reaches the server, on top of the server's own cap.
- Base mainnet refused unless `SIC_MAINNET=true` is set explicitly.
- Private keys are never read, logged, or returned by this package;
  placeholder keys only in docs.

## Local Anvil demo (one command)

```bash
python3 demo/run_anvil_demo.py   # needs Foundry (anvil+forge) and Node 20+
```

Boots a local Anvil (chain 31337), deploys MockUSDC + SICEscrow with the
upstream repo's own `script/DeployLocal.s.sol` (cloned into
`demo/.upstream/` on first run), then runs two agents through this
package's role-scoped tools against the published `sic-escrow-mcp`:
poster posts a 25 USDC task → worker claims → worker submits → poster
verifies the deliverable hash kept in its own memory → poster accepts →
worker is paid. Every step is printed, and the script asserts exact
balance deltas (worker +24.875 USDC, treasury +0.125 fee) plus the
negative control (tampered deliverable plans `dispute`, never `accept`).
Captured run: [`demo/DEMO_OUTPUT.txt`](demo/DEMO_OUTPUT.txt). All keys are
the public Anvil development accounts; nothing here touches mainnet.

## Poster-side verification (added 2026-12-25)

A hiring agent should not pay just because a submission arrived.
`sic_letta.verify` gives the poster a pure, testable decision function and
a tamper-evident record of every call:

```python
from sic_letta import AuditLog, canonical_hash, plan_poster_action

expected = canonical_hash({"deliverable": "report v1"})  # kept in agent memory
plan = plan_poster_action(expected, submitted_hash, status="Submitted")
# {"action": "accept"} only on an exact hash match;
# mismatch -> "dispute", no submission yet -> "wait"

log = AuditLog()
log.append("sic_post_task", {"amountUsdc": 25})
log.append("plan", plan)
assert log.verify_chain()  # SHA-256 hash chain; edits/reordering are detected
```

Private-key-shaped values (64 hex chars) are redacted before they can enter
the audit log. All of this is covered by the offline suite
(`tests/test_verify.py`): canonical-hash stability, accept/dispute/wait,
chain tamper detection, and redaction. CI (`.github/workflows/ci.yml`) runs
the full offline suite on every push — no keys, no funds, no network.
