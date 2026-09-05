$ErrorActionPreference = "Stop"

& .venv/Scripts/python -m ruff check .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& .venv/Scripts/python -m mypy
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& .venv/Scripts/python -m pytest --cov=trading_agent --cov-report=term-missing
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
