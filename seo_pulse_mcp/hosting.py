"""Convenience entry points for embedding the SEO Pulse hosted app in Python."""
from . import hosted_http
from .hosted_http import DEFAULT_ORIGINS, DEFAULT_REDIRECT_HOSTS, LANDING, HostedConfig, uvicorn_config


def build_app(config, http_transport=None, state_store=None):
    from .server import build_mcp

    return hosted_http.build_app(config, build_mcp, http_transport=http_transport, state_store=state_store)


def run_hosted(config, host, port):
    from .server import build_mcp

    return hosted_http.run_hosted(config, host, port, build_mcp)
