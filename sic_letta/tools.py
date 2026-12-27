"""Role-scoped Letta tool factories.

A Letta agent gets exactly one role's tools, so a poster agent physically
cannot claim/submit and a worker agent cannot post/accept its own work —
the split is in the tool list, not in a prompt. Each returned function is a
plain callable with a docstring + type hints, which is how Letta registers
tools (client.tools.create_from_function / upsert_from_function).
"""
from __future__ import annotations

from .client import SicMcpClient


def read_tools(client: SicMcpClient) -> list:
    def sic_quote(amount_usdc: float) -> dict:
        """Quote the SIC protocol fee for a task amount in USDC. Read-only."""
        return client.call("sic_quote", {"amountUsdc": str(amount_usdc)})

    def sic_list_tasks() -> dict:
        """List open SIC escrow tasks. Read-only, no wallet needed."""
        return client.call("sic_list_tasks", {})

    def sic_read_task(task_id: int) -> dict:
        """Read one SIC task by id: poster, worker, amount, status, deadline."""
        return client.call("sic_read_task", {"taskId": str(task_id)})

    return [sic_quote, sic_list_tasks, sic_read_task]


def poster_tools(client: SicMcpClient) -> list:
    """Tools for the hiring agent. No claim/submit tools in this list."""
    def sic_post_task(spec: str, amount_usdc: float, deadline_unix: int, worker: str = "") -> dict:
        """Lock USDC in a new SIC task. If worker (0x address) is given, the
        hire is atomic (postAndAssign). Dry-run unless writes are enabled."""
        args = {"spec": spec, "amountUsdc": str(amount_usdc), "deadline": str(deadline_unix)}
        if worker:
            args["worker"] = worker
        return client.call("sic_post_task", args)

    def sic_accept(task_id: int) -> dict:
        """Accept a submitted result; pays the worker minus the protocol fee."""
        return client.call("sic_accept", {"taskId": str(task_id)})

    def sic_refund(task_id: int) -> dict:
        """Refund an expired, unsubmitted task back to the poster. No fee."""
        return client.call("sic_refund", {"taskId": str(task_id)})

    return read_tools(client) + [sic_post_task, sic_accept, sic_refund]


def worker_tools(client: SicMcpClient) -> list:
    """Tools for the hired agent. No post/accept tools in this list."""
    def sic_claim(task_id: int) -> dict:
        """Claim an open SIC task as the connected signer."""
        return client.call("sic_claim", {"taskId": str(task_id)})

    def sic_submit(task_id: int, result: str) -> dict:
        """Submit the result text for a claimed task (hash stored on-chain)."""
        return client.call("sic_submit", {"taskId": str(task_id), "result": result})

    return read_tools(client) + [sic_claim, sic_submit]
