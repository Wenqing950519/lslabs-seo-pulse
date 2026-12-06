"""Offline deployment check; explicit input, no network or secret output."""
import argparse
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def read_env(path):
    result = {}
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        match = re.fullmatch(r'([A-Z][A-Z0-9_]*)=(.*)', line)
        if not match or match[1] in result:
            raise ValueError('invalid assignment')
        value = match[2].strip()
        if value.startswith(('"', "'")):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValueError('unclosed quote')
            value = value[1:-1]
        result[match[1]] = value
    return result

def validate(env):
    errors = []
    required = ('SEO_PULSE_PUBLIC_URL', 'SEO_PULSE_GOOGLE_WEB_CLIENT_ID',
                'SEO_PULSE_GOOGLE_WEB_CLIENT_SECRET', 'SEO_PULSE_TOKEN_KEYS',
                'SEO_PULSE_FIRESTORE_PROJECT', 'SEO_PULSE_STATE_HMAC_KEY')
    for key in required:
        value = env.get(key, '').strip()
        if not value or re.search(r'REPLACE_ME|YOUR_|CHANGE_ME|^<.*>$', value):
            errors.append(f'{key}: missing or placeholder')
    for key, expected in [('SEO_PULSE_CONNECTOR', 'google'), ('SEO_PULSE_TRANSPORT', 'http')]:
        if env.get(key) != expected:
            errors.append(f'{key}: must be {expected} (Dockerfile supplies this default)')
    local_only = ('SEO_PULSE_GSC_SITE_URL', 'SEO_PULSE_GA4_PROPERTY_ID', 'SEO_PULSE_PRODUCTION_HOSTS',
                  'SEO_PULSE_GOOGLE_CLIENT_SECRET', 'SEO_PULSE_TOKEN_DIR')
    errors.extend(f'{key}: local-only setting must not be used in hosted deployment'
                  for key in local_only if env.get(key))
    if env.get('SEO_PULSE_OPEN_SIGNUP', '0') not in ('0', '1'):
        errors.append('SEO_PULSE_OPEN_SIGNUP: use 0 or 1')
    if env.get('GOOGLE_APPLICATION_CREDENTIALS') and not Path(env['GOOGLE_APPLICATION_CREDENTIALS']).expanduser().is_file():
        errors.append('GOOGLE_APPLICATION_CREDENTIALS: mounted credential file missing')
    try:
        from seo_pulse_mcp.hosted_http import HostedConfig
        from seo_pulse_mcp.auth import TokenCodec
    except ImportError:
        errors.append('dependencies: install locked google/hosted extras before checking')
        return errors
    try:
        config = HostedConfig.from_env(env)
        TokenCodec(config.token_keys)
    except Exception:
        # Catch everything: any exception message here can contain input values (secrets),
        # and an uncaught one would print them in a traceback. Never echo them.
        errors.append('hosted config invalid: check HTTPS origin, required fields, invitation policy, HMAC/namespace, Fernet keys and numeric limits')
    return errors

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--env-file')
    group.add_argument('--process-env', action='store_true')
    args = parser.parse_args()
    try:
        env = dict(os.environ) if args.process_env else read_env(args.env_file)
    except (OSError, ValueError):
        print('ERROR: cannot read configuration; use unique KEY=value lines, no shell expansion')
        return 1
    errors = validate(env)
    for error in errors:
        print(f'ERROR {error}')
    print(f'FAIL: {len(errors)} configuration issues' if errors else
          'PASS: offline checks only; ADC/IAM, Firestore state, DNS, OAuth and secret continuity remain unverified.')
    return int(bool(errors))

if __name__ == '__main__':
    sys.exit(main())
