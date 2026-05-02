"""FastAPI application factory + lifespan."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import config_routes, events, health, oauth, prospects, threads, threads_actions
from app.email.inbound.poller import GmailPoller
from app.logging import RequestIDMiddleware, configure_logging, get_logger
from app.settings import get_settings, load_app_config

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Process startup/shutdown. Boot the Gmail poller here."""

    settings = get_settings()
    configure_logging(env=settings.env, log_level=settings.log_level)
    log.info("app.startup", env=settings.env, version=__version__)

    try:
        load_app_config()
        log.info("config.loaded", path=settings.config_yaml_path)
    except FileNotFoundError:
        log.warning("config.missing", path=settings.config_yaml_path)

    poller = GmailPoller()
    poller.start()
    app.state.gmail_poller = poller

    try:
        yield
    finally:
        await poller.stop()
        log.info("app.shutdown")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(env=settings.env, log_level=settings.log_level)

    app = FastAPI(
        title="Email Wake-Up Agent",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
    )

    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    app.include_router(health.router)
    app.include_router(oauth.router)
    app.include_router(prospects.router)
    app.include_router(threads.router)
    app.include_router(threads_actions.router)
    app.include_router(config_routes.router)
    app.include_router(events.router)

    return app


app = create_app()
