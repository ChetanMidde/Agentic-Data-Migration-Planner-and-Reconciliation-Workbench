import base64
import secrets

from starlette.exceptions import HTTPException
from starlette.responses import PlainTextResponse
from starlette.staticfiles import StaticFiles

from . import config

HEALTH_PATH = "/healthz"


class PasswordGate:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        password = config.app_password()
        if scope["type"] != "http" or not password or scope["path"] == HEALTH_PATH:
            return await self.app(scope, receive, send)
        header = dict(scope["headers"]).get(b"authorization", b"")
        if secrets.compare_digest(_password_from(header), password.encode()):
            return await self.app(scope, receive, send)
        response = PlainTextResponse("Password required.", 401, {"WWW-Authenticate": 'Basic realm="DataFlow AI", charset="UTF-8"'})
        await response(scope, receive, send)


def _password_from(header: bytes) -> bytes:
    scheme, _, value = header.partition(b" ")
    if scheme.lower() != b"basic":
        return b""
    try:
        return base64.b64decode(value, validate=True).partition(b":")[2]
    except ValueError:
        return b""


class Website(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or scope["path"].startswith("/api/"):
                raise
            return await super().get_response("index.html", scope)


def require_password_online() -> None:
    if config.is_hosted() and not config.app_password():
        raise RuntimeError("APP_PASSWORD is not set. Set it before putting the app online.")
