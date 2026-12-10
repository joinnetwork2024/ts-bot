"""AgentCore Gateway / MCP wiring for ts-bot.

UNVERIFIED — the VM has no strands / boto3 installed, so this module has
never been imported or run here. It only activates when the
``TSBOT_GATEWAY_MCP_URL`` environment variable is set to the Gateway's MCP
endpoint; without it :func:`get_gateway_tools` returns ``[]`` and the agent
runs with no tools, exactly as before. Verify with ``agentcore dev`` on a
machine with the Gateway deployed and the agent dependencies installed, and
fix the import paths below if Strands has moved them.

Pattern (Strands MCP client): the agent connects to the AgentCore Gateway
as an MCP client; the Gateway exposes the Lambda tools (network-info,
Athena Flow Logs) as MCP tools. The agent never calls Lambda or EC2
directly — every tool call goes through the Gateway, which is the
perimeter that sees it (S25: the security question is what is routed).

Lifecycle: the MCP client is kept in a module-level cache and never closed.
The tools it returns are bound to that client session, so closing it would
break them. That is fine for the PoC — in the Runtime the process lifetime
is the agent lifetime — but a production setup should manage the client
lifecycle explicitly instead of leaking it.
"""

import os

_CLIENTS = {}


def get_gateway_tools():
    """Tools from the AgentCore Gateway, or [] when no Gateway is configured."""
    url = os.environ.get("TSBOT_GATEWAY_MCP_URL", "").strip()
    if not url:
        return []
    if url in _CLIENTS:
        return _CLIENTS[url]["tools"]
    # Imports are lazy on purpose: they fail loudly at startup when the
    # Gateway IS configured but the imports are wrong, and cost nothing
    # when it is not configured at all.
    from mcp.client.streamable_http import streamablehttp_client
    from strands.tools.mcp import MCPClient

    client = MCPClient(lambda: streamablehttp_client(url))
    client.__enter__()
    tools = client.list_tools_sync()
    _CLIENTS[url] = {"client": client, "tools": tools}
    return tools
