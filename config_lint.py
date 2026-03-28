#!/usr/bin/env python3
"""config_lint — Lint and validate JSON/TOML/INI config files.

Usage:
    config_lint.py check config.json
    config_lint.py check config.toml
    config_lint.py check config.ini
    config_lint.py format config.json
    config_lint.py schema config.json --required "host,port,database"
    config_lint.py compare config.json config.prod.json
"""

import sys
import os
import re
import json
import argparse
import configparser
from pathlib import Path


def detect_format(path):
    ext = Path(path).suffix.lower()
    if ext in ('.json', '.jsonc'):
        return 'json'
    elif ext == '.toml':
        return 'toml'
    elif ext in ('.ini', '.cfg', '.conf'):
        return 'ini'
    elif ext in ('.env',):
        return 'env'
    return None


def load_file(path):
    """Load config file, return (data, format, errors)."""
    fmt = detect_format(path)
    
    with open(path) as f:
        content = f.read()
    
    errors = []
    data = None
    
    if fmt == 'json':
        # Strip comments for JSONC
        stripped = re.sub(r'//.*$', '', content, flags=re.MULTILINE)
        stripped = re.sub(r'/\*.*?\*/', '', stripped, flags=re.DOTALL)
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as e:
            errors.append(f'JSON parse error: {e}')
    
    elif fmt == 'toml':
        try:
            import tomllib
            data = tomllib.loads(content)
        except ImportError:
            try:
                import tomli
                data = tomli.loads(content)
            except ImportError:
                errors.append('TOML support requires Python 3.11+ or tomli package')
        except Exception as e:
            errors.append(f'TOML parse error: {e}')
    
    elif fmt == 'ini':
        parser = configparser.ConfigParser()
        try:
            parser.read_string(content)
            data = {s: dict(parser[s]) for s in parser.sections()}
        except configparser.Error as e:
            errors.append(f'INI parse error: {e}')
    
    elif fmt == 'env':
        data = {}
        for i, line in enumerate(content.split('\n'), 1):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' not in line:
                errors.append(f'Line {i}: missing = separator')
                continue
            key, val = line.split('=', 1)
            data[key.strip()] = val.strip().strip('"\'')
    
    else:
        # Try JSON first, then INI
        try:
            data = json.loads(content)
            fmt = 'json'
        except json.JSONDecodeError:
            errors.append(f'Unknown format for {path}')
    
    return data, fmt, errors


def lint_check(data, path):
    """Run common lint checks on config data."""
    warnings = []
    
    if isinstance(data, dict):
        # Check for empty values
        for key, val in data.items():
            if val == '' or val is None:
                warnings.append(f'Empty value: {key}')
            if isinstance(val, str):
                # Detect potential secrets
                lower_key = key.lower()
                if any(s in lower_key for s in ('password', 'secret', 'token', 'api_key', 'private_key')):
                    if val and not val.startswith('${') and not val.startswith('env:'):
                        warnings.append(f'⚠️  Possible plaintext secret: {key}')
                # Detect localhost in prod-looking files
                if 'localhost' in val or '127.0.0.1' in val:
                    if 'prod' in path.lower() or 'production' in path.lower():
                        warnings.append(f'Localhost reference in production config: {key}')
            if isinstance(val, dict):
                sub_warnings = lint_check(val, path)
                warnings.extend(f'{key}.{w}' for w in sub_warnings)
    
    return warnings


def cmd_check(args):
    for path in args.files:
        data, fmt, errors = load_file(path)
        
        print(f'📄 {path} ({fmt or "unknown"})')
        
        if errors:
            for e in errors:
                print(f'  ❌ {e}')
            continue
        
        print(f'  ✅ Valid {fmt}')
        
        # Stats
        if isinstance(data, dict):
            def count_keys(d, depth=0):
                total = 0
                for v in d.values():
                    total += 1
                    if isinstance(v, dict):
                        total += count_keys(v, depth + 1)
                return total
            print(f'  Keys: {count_keys(data)}')
        
        # Lint
        warnings = lint_check(data, path)
        for w in warnings:
            print(f'  ⚠️  {w}')
        
        if not warnings:
            print(f'  ✅ No lint issues')
        print()


def cmd_format(args):
    data, fmt, errors = load_file(args.file)
    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        sys.exit(1)
    
    if fmt == 'json':
        output = json.dumps(data, indent=args.indent, sort_keys=args.sort_keys)
        if args.inplace:
            with open(args.file, 'w') as f:
                f.write(output + '\n')
            print(f'Formatted {args.file}')
        else:
            print(output)
    else:
        print(f'Format only supports JSON (got {fmt})', file=sys.stderr)


def cmd_schema(args):
    data, fmt, errors = load_file(args.file)
    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        sys.exit(1)
    
    if not isinstance(data, dict):
        print('Schema check requires a dict/object config')
        sys.exit(1)
    
    required = [k.strip() for k in args.required.split(',')]
    
    # Flatten nested keys with dots
    def flatten(d, prefix=''):
        result = {}
        for k, v in d.items():
            key = f'{prefix}.{k}' if prefix else k
            result[key] = v
            if isinstance(v, dict):
                result.update(flatten(v, key))
        return result
    
    flat = flatten(data)
    
    missing = []
    for req in required:
        if req not in flat and req not in data:
            missing.append(req)
    
    if missing:
        print(f'❌ Missing required keys: {", ".join(missing)}')
        sys.exit(1)
    else:
        print(f'✅ All {len(required)} required keys present')


def cmd_compare(args):
    data_a, fmt_a, err_a = load_file(args.file_a)
    data_b, fmt_b, err_b = load_file(args.file_b)
    
    if err_a or err_b:
        for e in err_a + err_b:
            print(e, file=sys.stderr)
        sys.exit(1)
    
    if not isinstance(data_a, dict) or not isinstance(data_b, dict):
        print('Compare requires dict configs')
        sys.exit(1)
    
    keys_a = set(data_a.keys())
    keys_b = set(data_b.keys())
    
    only_a = keys_a - keys_b
    only_b = keys_b - keys_a
    diff_vals = {k for k in keys_a & keys_b if data_a[k] != data_b[k]}
    
    if only_a:
        print(f'Only in {args.file_a}: {", ".join(sorted(only_a))}')
    if only_b:
        print(f'Only in {args.file_b}: {", ".join(sorted(only_b))}')
    if diff_vals:
        print(f'Different values:')
        for k in sorted(diff_vals):
            print(f'  {k}: {json.dumps(data_a[k])} → {json.dumps(data_b[k])}')
    if not only_a and not only_b and not diff_vals:
        print('✅ Configs are identical')


def main():
    p = argparse.ArgumentParser(description='Config file linter and validator')
    sub = p.add_subparsers(dest='cmd', required=True)

    s = sub.add_parser('check', help='Validate and lint config files')
    s.add_argument('files', nargs='+')
    s.set_defaults(func=cmd_check)

    s = sub.add_parser('format', help='Format/pretty-print config')
    s.add_argument('file')
    s.add_argument('--indent', type=int, default=2)
    s.add_argument('--sort-keys', action='store_true')
    s.add_argument('--inplace', '-i', action='store_true')
    s.set_defaults(func=cmd_format)

    s = sub.add_parser('schema', help='Validate required keys')
    s.add_argument('file')
    s.add_argument('--required', required=True, help='Comma-separated required keys')
    s.set_defaults(func=cmd_schema)

    s = sub.add_parser('compare', help='Compare two config files')
    s.add_argument('file_a')
    s.add_argument('file_b')
    s.set_defaults(func=cmd_compare)

    args = p.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
