"""The packaged module entry point must build hosted tools from its own registry."""
import subprocess
import sys
from textwrap import dedent

import pytest


def test_hosted_module_start_does_not_import_its_entrypoint_twice():
    pytest.importorskip("google.auth")
    script = dedent("""
        import os
        import runpy
        import sys
        from unittest.mock import patch
        from cryptography.fernet import Fernet

        env = {
            "SEO_PULSE_PUBLIC_URL": "https://pulse.example.test",
            "SEO_PULSE_GOOGLE_WEB_CLIENT_ID": "test-client",
            "SEO_PULSE_GOOGLE_WEB_CLIENT_SECRET": "test-secret",
            "SEO_PULSE_TOKEN_KEYS": Fernet.generate_key().decode(),
            "SEO_PULSE_ALLOWED_EMAILS": "test@example.com",
            "SEO_PULSE_FIRESTORE_PROJECT": "test-project",
            "SEO_PULSE_STATE_HMAC_KEY": "test-only-" * 4,
        }
        sys.argv = ["seo-pulse", "serve", "--transport", "http"]
        with patch.dict(os.environ, env, clear=True), patch("seo_pulse_mcp.admission.FirestoreBackend"), \\
             patch("uvicorn.Server.run") as run:
            runpy.run_module("seo_pulse_mcp.server", run_name="__main__")
            run.assert_called_once()
        assert "seo_pulse_mcp.server" not in sys.modules, "hosted mode loaded the tool registry twice"
    """)
    subprocess.run([sys.executable, "-c", script], check=True, timeout=30)
