param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$WorkflowClinicArgs
)

$repoRoot = Split-Path -Parent $PSScriptRoot
$python = "C:\Users\LENOVO\AppData\Local\Programs\Python\Python310\python.exe"

if (-not (Test-Path $python)) {
    throw "Python interpreter not found at $python"
}

if (-not $env:OPENAI_BASE_URL) {
    $env:OPENAI_BASE_URL = "https://new.lemonapi.site/v1"
}
if (-not $env:OPENAI_MODEL) {
    $env:OPENAI_MODEL = "[L]c/claude-opus-4-6"
}
if (-not $env:OPENAI_TIMEOUT_SECONDS) {
    $env:OPENAI_TIMEOUT_SECONDS = "180"
}

if (-not $env:OPENAI_API_KEY) {
    throw "OPENAI_API_KEY is not configured. Run scripts\\configure_claude_provider.ps1 first."
}

Push-Location $repoRoot
try {
    & $python -m workflow_clinic @WorkflowClinicArgs
}
finally {
    Pop-Location
}
