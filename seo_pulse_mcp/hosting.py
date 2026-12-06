"""Convenience entry points for embedding the SEO Pulse hosted app in Python."""
from . import hosted_http
# Re-exported so embedders import everything from this module; `X as X` marks an intentional export.
from .hosted_http import (
    DEFAULT_ORIGINS as DEFAULT_ORIGINS,
    DEFAULT_REDIRECT_HOSTS as DEFAULT_REDIRECT_HOSTS,
    LANDING as LANDING,
    HostedConfig as HostedConfig,
    uvicorn_config as uvicorn_config,
)


def build_app(config, http_transport=None, state_store=None):
    from .server import build_mcp

    return hosted_http.build_app(config, build_mcp, http_transport=http_transport, state_store=state_store)


def run_hosted(config, host, port):
    from .server import build_mcp

    return hosted_http.run_hosted(config, host, port, build_mcp)
