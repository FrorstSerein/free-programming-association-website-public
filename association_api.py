from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
from urllib.parse import urlsplit

from anyio import CancelScope
from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import Response, StreamingResponse

from association import RequestError, SiteConfig, SiteRequest, initialize
from registration import live_verification


class ManagedStream(StreamingResponse):
    def __init__(self, result):
        self.source = result.stream
        super().__init__(self.source, status_code=result.status, headers=result.headers)

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            # Release the encrypted read snapshot even on early disconnect.
            with CancelScope(shield=True):
                await run_in_threadpool(self.source.close)


def configuration():
    origin = os.environ["ASSOCIATION_PUBLIC_ORIGIN"]
    url = urlsplit(origin)
    if (
        (url.scheme != "https" and not (
            url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost", "::1"}))
        or not url.hostname
        or url.username is not None
        or url.path
        or origin != f"{url.scheme}://{url.netloc}"
        or any(char.isspace() for char in origin)
        or url.port == 0
    ):
        raise ValueError("ASSOCIATION_PUBLIC_ORIGIN must be an exact HTTPS origin (HTTP only on loopback)")
    register = os.environ.get("ASSOCIATION_REGISTRATION_OPEN", "0")
    if register not in {"0", "1"}:
        raise ValueError("ASSOCIATION_REGISTRATION_OPEN must be 0 or 1")
    directory = Path(os.environ["ASSOCIATION_DATA_DIR"]).resolve()
    verification = None
    if register == "1":
        try:
            verification = live_verification()
        except ValueError as error:
            logging.getLogger(__name__).warning("Self-registration is closed. %s", error)
    return SiteConfig(directory / "association.sqlite3", origin, register == "1", verification)


def create_app():
    @asynccontextmanager
    async def lifespan(app):
        app.state.site_config = configuration()
        await run_in_threadpool(initialize, app.state.site_config.db_path)
        yield

    application = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False, lifespan=lifespan
    )

    @application.api_route(
        "/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE"],
        include_in_schema=False,
    )
    async def serve(request: Request):
        target = request.scope["raw_path"].decode("latin-1")
        query = request.scope["query_string"]
        if query:
            target += "?" + query.decode("latin-1")
        incoming = SiteRequest(request.app.state.site_config, request.method, target, request.headers)
        body = bytearray()
        try:
            incoming.prepare()
            if request.method == "POST":
                declared = incoming.declared_size()
                async for chunk in request.stream():
                    if len(body) + len(chunk) > incoming.body_limit:
                        raise RequestError(413, "上传文件太大。")
                    body.extend(chunk)
                if declared is not None and len(body) != declared:
                    raise RequestError(400, "上传内容不完整。")
            result = await run_in_threadpool(incoming.dispatch, body)
        except RequestError as error:
            result = incoming.error_response(error)
        except ClientDisconnect:
            return Response(status_code=400)
        if result.stream is not None:
            return ManagedStream(result)
        return Response(
            result.data if request.method != "HEAD" else b"",
            status_code=result.status,
            headers=result.headers,
        )

    return application


app = create_app()
