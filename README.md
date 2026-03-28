# config_lint

Lint and validate JSON/TOML/INI/.env config files. Secret detection, schema validation, comparison.

## Usage

```bash
# Validate and lint
python3 config_lint.py check config.json
python3 config_lint.py check config.toml settings.ini

# Format JSON
python3 config_lint.py format config.json --sort-keys
python3 config_lint.py format config.json -i  # In-place

# Validate required keys
python3 config_lint.py schema config.json --required "host,port,database"

# Compare configs
python3 config_lint.py compare config.json config.prod.json
```

## Features
- Multi-format: JSON, JSONC, TOML, INI, .env
- Secret detection (plaintext passwords, API keys)
- Localhost-in-production warnings
- Required key validation
- Config comparison

## Zero dependencies. Single file. Python 3.8+.
