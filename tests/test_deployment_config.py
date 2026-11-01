import os
import subprocess
import sys
from pathlib import Path
from cryptography.fernet import Fernet

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/check_deployment.py'

def run(values):
    env = {k: v for k, v in os.environ.items() if not k.startswith(('SEO_PULSE_', 'GOOGLE_APPLICATION'))}
    env.update(values)
    return subprocess.run([sys.executable, str(SCRIPT), '--process-env'], env=env, capture_output=True, text=True)

def complete():
    return dict(SEO_PULSE_PUBLIC_URL='https://pulse.example.com', SEO_PULSE_CONNECTOR='google',
                SEO_PULSE_TRANSPORT='http', SEO_PULSE_GOOGLE_WEB_CLIENT_ID='synthetic-client',
                SEO_PULSE_GOOGLE_WEB_CLIENT_SECRET='secret-do-not-print',
                SEO_PULSE_TOKEN_KEYS=Fernet.generate_key().decode(), SEO_PULSE_FIRESTORE_PROJECT='fixture-project',
                SEO_PULSE_STATE_HMAC_KEY='x' * 40, SEO_PULSE_ALLOWED_EMAILS='tester@example.com')

def test_missing_and_no_secret_output():
    result = run({'SEO_PULSE_GOOGLE_WEB_CLIENT_SECRET': 'secret-do-not-print'})
    assert result.returncode == 1
    assert 'SEO_PULSE_TOKEN_KEYS' in result.stdout
    assert 'secret-do-not-print' not in result.stdout + result.stderr

def test_complete_offline_and_invalid_runtime_settings():
    values = complete()
    assert run(values).returncode == 0
    for override in [{'SEO_PULSE_TOKEN_KEYS': 'bad-secret'}, {'SEO_PULSE_RATE_PER_MINUTE': 'secret-do-not-print'},
                     {'SEO_PULSE_GSC_SITE_URL': 'sc-domain:private.example'}, {'SEO_PULSE_ALLOWED_EMAILS': ''},
                     {'SEO_PULSE_CONNECTOR': 'fixture'}]:
        result = run(values | override)
        assert result.returncode == 1
        assert 'secret-do-not-print' not in result.stdout + result.stderr

def test_file_is_explicit_and_duplicate_values_are_never_echoed(tmp_path):
    config = tmp_path / 'settings.env'
    config.write_text('\ufeff' + '\n'.join(f'{k}="{v}"' for k, v in complete().items()), encoding='utf-8')
    command = [sys.executable, str(SCRIPT), '--env-file', str(config)]
    result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    with config.open('a', encoding='utf-8') as output:
        output.write('\nSEO_PULSE_TOKEN_KEYS=do-not-print-this')
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 1
    assert 'do-not-print-this' not in result.stdout + result.stderr

def test_empty_template_is_not_deployable():
    result = subprocess.run([sys.executable, str(SCRIPT), '--env-file', str(SCRIPT.parents[1] / 'hosting.example.env')], capture_output=True, text=True)
    assert result.returncode == 1
    assert 'SEO_PULSE_TOKEN_KEYS' in result.stdout
