# Scan the full git history for secrets with gitleaks (the same check as CI).
# Findings are redacted; never paste secret values into issues or chat.
param([string]$Gitleaks = "gitleaks")

$ErrorActionPreference = "Stop"

if (-not (Get-Command $Gitleaks -ErrorAction SilentlyContinue)) {
    Write-Error "gitleaks not found. Install v8.30.1 (checksum-verified release) or pass -Gitleaks <path>."
    exit 2
}
& $Gitleaks git . --redact --verbose --exit-code 1
exit $LASTEXITCODE
