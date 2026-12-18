"""Public, read-only MCP: lets people ask whether their lost skis, snowboard or poles are being held.

Deliberately narrower than the internal app and its agent. It shows only skis
currently held as lost, never who picked anything up. Ownership is verified in
person at the desk, so keep identifying details out of descriptions.

Run locally: python -m ski_poc.backend.mcp_server
"""
import os

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from . import database

server = MCPServer(name='Ski Lost and Found', instructions=(
    'Use list_lost_skis to tell someone whether skis, snowboards or poles matching their description are being held. '
    'Suggest visiting the security desk to claim them; ownership is checked in person.'))

@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
def list_lost_skis() -> dict:
    """List gear (skis, snowboards, poles) currently held at lost and found, with type, description and when it was logged."""
    return {'items': database.list_lost_for_public()}

def transport_security():
    """Localhost only, unless MCP_PUBLIC_HOST names a tunnel (e.g. abc.ngrok-free.app) for a remote client.

    The SDK rejects any other Host header, which blocks DNS-rebinding attacks from web pages.
    Allowing a tunnel host publishes this read-only tool to anyone with the URL: it has no login.
    """
    public = os.getenv('MCP_PUBLIC_HOST', '').strip()
    if not public:
        return None  # The SDK's default: localhost only.
    return TransportSecuritySettings(
        allowed_hosts=['127.0.0.1:*', 'localhost:*', '[::1]:*', public],
        allowed_origins=['http://127.0.0.1:*', 'http://localhost:*', f'https://{public}', 'https://chatgpt.com'])


if __name__ == '__main__':
    database.initialize()
    server.run('streamable-http', host='127.0.0.1', port=8004,
               streamable_http_path='/mcp', stateless_http=False, transport_security=transport_security())
