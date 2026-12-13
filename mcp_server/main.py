
from starlette.responses import JSONResponse

from mcp_server.server import mcp
from mcp_server.auth import authenticate_mcp_token


class BearerTokenMiddleware:
    """
    Require a valid application JWT for MCP HTTP requests.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):

        # Allow application lifespan events to pass through.
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Protect the MCP endpoint.
        if scope.get("path") == "/mcp":

            headers = dict(scope.get("headers", []))
            authorization = headers.get(b"authorization", b"").decode(
                "utf-8"
            )

            parts = authorization.split()

            if len(parts) != 2 or parts[0].lower() != "bearer":
                response = JSONResponse(
                    status_code=401,
                    content={"detail": "Authentication required."},
                )
                await response(scope, receive, send)
                return

            token = parts[1]

            authenticated_user = authenticate_mcp_token(token)

            if authenticated_user is None:
                response = JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid or expired access token."},
                )
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)


# Create the Streamable HTTP application.
mcp_http_app = mcp.streamable_http_app(
    stateless_http=True
)

# Protect the MCP HTTP endpoint.
app = BearerTokenMiddleware(mcp_http_app)
