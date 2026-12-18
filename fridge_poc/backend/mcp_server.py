"""Local MCP server for the same inventory used by the fridge application.

Start from fridge_poc with: python -m backend.mcp_server
The HTTP listener stays on localhost. A secure tunnel or authenticated HTTPS
deployment is needed for a remote client.
"""
import logging

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from backend import database
from backend.tools.analytics import summarize_inventory
from backend.tools.usage import UsageItem, UsageProposal, confirm_proposal, create_proposal

# Keep HTTP client logs from ever printing provider URLs containing API keys.
logging.getLogger("httpx").setLevel(logging.WARNING)

server = MCPServer(
    name="Fridge Inventory",
    instructions="Read inventory and create validated, user-confirmed deductions. Never assume a proposal was applied.",
)


@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
def list_inventory() -> dict:
    """Read the latest saved inventory, including stable item IDs and units."""
    items, revision = database.read_snapshot()
    return {"items": items, "revision": revision}


@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
def inventory_overview(threshold_percent: float = 50) -> dict:
    """Summarize inventory and find items at or below a fullness percentage."""
    if not 0 <= threshold_percent <= 100:
        raise ValueError("Threshold must be between 0 and 100.")
    return summarize_inventory(database.read_inventory(), threshold_percent)


class Approval(BaseModel):
    confirm: bool = Field(description="Approve the exact inventory deductions shown.")


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True,
                                        idempotentHint=False, openWorldHint=False))
async def deduct_inventory(reason: str, changes: list[UsageItem], ctx: Context) -> dict:
    """Preview and deduct known quantities. Requires an interactive confirmation.

    Find exact item IDs and matching units with list_inventory first. This tool
    asks the client to confirm a preview before applying the transaction.
    """
    try:
        proposal = create_proposal(UsageProposal(reason=reason, changes=changes))
    except ValueError as exc:
        return {"status": "rejected", "message": str(exc)}
    lines = [f'{row["name"]}: {row["before"]} → {row["after"]} {row["unit"]}'
             for row in proposal["changes"]]
    preview = "Confirm these inventory deductions?\n" + "\n".join(lines)
    try:
        response = await ctx.elicit(preview, schema=Approval)
    except Exception as exc:
        logging.getLogger(__name__).warning("MCP confirmation unavailable: %s", type(exc).__name__)
        # Never apply if the client cannot provide an interactive response.
        return {"status": "not_applied", "message": "The client could not provide confirmation."}
    if response.action != "accept" or response.data is None or not response.data.confirm:
        return {"status": "not_applied", "message": "Confirmation was not provided."}
    try:
        return confirm_proposal(proposal["proposal_id"])
    except ValueError as exc:
        return {"status": "not_applied", "message": str(exc)}


if __name__ == "__main__":
    server.run("streamable-http", host="127.0.0.1", port=8002,
               streamable_http_path="/mcp", stateless_http=False)
