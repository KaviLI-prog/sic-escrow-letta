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
  placeholder keys only in docs. Local Anvil demo (repo mock USDC + deploy
  flow, two agents post → claim/assign → submit → accept → paid) ships with
  the full delivery; the offline test suite above covers the client, the
  safety gates, and the role split today.
