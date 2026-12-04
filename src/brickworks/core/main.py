import json
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from logging.config import dictConfig
from typing import Any

from fastapi import FastAPI

from brickworks.config import BrickworksApp, get_bricks
from brickworks.core.env import settings
from brickworks.core.log_context import RequestContextFilter, RequestLogContextMiddleware
from brickworks.core.services.cronjob_service import CronjobService


class JsonFormatter(logging.Formatter):
    """Renders each log record as a single JSON line.

    Used for both our own loggers and uvicorn's, so app logs and
    request/access logs share one format and can be shipped to the same
    log pipeline (e.g. Loki).
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            # Which tenant this request belongs to (multi-tenant deployment).
            # domain is set for virtually every request (from the Origin/Referer
            # header); tenant_uuid only once a dependency has resolved it, so it's
            # absent for requests that never reach get_tenant / get_current_user.
            "domain": getattr(record, "domain", None),
            "tenant_uuid": getattr(record, "tenant_uuid", None),
            # Reserved for request/trace correlation; populated once a
            # request-id middleware is added (tracked separately for Sentry
            # correlation). Left as None until then.
            "trace_id": getattr(record, "trace_id", None),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


# Define logging configuration
def build_logging_config() -> dict[str, Any]:
    if settings.LOG_FORMAT == "console":
        # Human-readable local-dev format: reuses uvicorn's own colorized
        # formatters for uvicorn's loggers (so request/access logs look exactly
        # like uvicorn's familiar default output) and a matching colorized
        # format for our own loggers. Deliberately omits timestamp/domain/
        # tenant_uuid/trace_id - those matter for correlating logs shipped from
        # many machines/tenants in production, not for a single local backend.
        return {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "console": {
                    "()": "uvicorn.logging.DefaultFormatter",
                    "fmt": "%(levelprefix)s %(name)s - %(message)s",
                },
                "uvicorn_default": {
                    "()": "uvicorn.logging.DefaultFormatter",
                    "fmt": "%(levelprefix)s %(message)s",
                },
                "uvicorn_access": {
                    "()": "uvicorn.logging.AccessFormatter",
                    "fmt": '%(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
                },
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "console",
                    "level": "INFO",
                },
                "uvicorn_default": {
                    "class": "logging.StreamHandler",
                    "formatter": "uvicorn_default",
                    "stream": "ext://sys.stderr",
                },
                "uvicorn_access": {
                    "class": "logging.StreamHandler",
                    "formatter": "uvicorn_access",
                    "stream": "ext://sys.stdout",
                },
            },
            "root": {
                "handlers": ["console"],
                "level": "INFO",
            },
            "loggers": {
                "uvicorn": {"handlers": ["uvicorn_default"], "level": "INFO", "propagate": False},
                "uvicorn.error": {"level": "INFO"},
                "uvicorn.access": {"handlers": ["uvicorn_access"], "level": "INFO", "propagate": False},
            },
        }

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "json": {
                "()": JsonFormatter,
            },
        },
        "filters": {
            "request_context": {
                "()": RequestContextFilter,
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "json",
                "filters": ["request_context"],
                "level": "INFO",
            },
        },
        "root": {
            "handlers": ["console"],
            "level": "INFO",
        },
        # uvicorn normally installs its own colorized formatters on these
        # loggers with propagate=False, which would keep request/access
        # logs out of our JSON pipeline. Drop their handlers so records
        # propagate to root and get formatted the same way as our own logs.
        "loggers": {
            "uvicorn": {"handlers": [], "propagate": True},
            "uvicorn.error": {"handlers": [], "propagate": True},
            "uvicorn.access": {"handlers": [], "propagate": True},
        },
    }


LOGGING_CONFIG = build_logging_config()


def setup_logging() -> None:
    dictConfig(LOGGING_CONFIG)


# Call setup_logging at the start of the application
setup_logging()

logger = logging.getLogger(__name__)


def create_app(for_testing: bool = False, run_background_services: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        """
        Function that handles startup and shutdown events.
        To understand more, read https://fastapi.tiangolo.com/advanced/events/
        """
        if run_background_services and not for_testing:
            CronjobService.start()

        yield

        if run_background_services and not for_testing:
            await CronjobService.stop_and_wait()

    app_base = FastAPI(
        lifespan=lifespan,
    )
    # Registered directly on app_base (not app_api), so it wraps the mount and
    # DBSessionMiddleware entirely rather than nesting inside them. See
    # RequestLogContextMiddleware's docstring for why that placement matters.
    app_base.add_middleware(RequestLogContextMiddleware)
    app_api = BrickworksApp()

    # Register all routers from the bricks
    for brick in get_bricks():
        brick.init_app(app=app_api)

    app_api.compile_middleware()

    app_base.mount(settings.API_BASE_PATH, app_api)

    logger.info("Starting FastAPI application")

    return app_base
