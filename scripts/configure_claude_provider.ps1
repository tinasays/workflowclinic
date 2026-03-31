param(
    [string]$ApiKey,
    [string]$BaseUrl = "https://new.lemonapi.site/v1",
    [string]$Model = "[L]c/claude-opus-4-6",
    [int]$TimeoutSeconds = 180,
    [switch]$Persist
)

if (-not $ApiKey) {
    $ApiKey = Read-Host "Enter your provider API key"
}

if (-not $ApiKey) {
    throw "An API key is required."
}

$settings = @{
    OPENAI_API_KEY = $ApiKey
    OPENAI_BASE_URL = $BaseUrl
    OPENAI_MODEL = $Model
    OPENAI_TIMEOUT_SECONDS = [string]$TimeoutSeconds
}

foreach ($entry in $settings.GetEnumerator()) {
    Set-Item -Path "Env:$($entry.Key)" -Value $entry.Value
    if ($Persist) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "User")
    }
}

[pscustomobject]@{
    ApiKeyConfigured = $true
    BaseUrl = $settings.OPENAI_BASE_URL
    Model = $settings.OPENAI_MODEL
    Timeout = $settings.OPENAI_TIMEOUT_SECONDS
    Persisted = [bool]$Persist
} | Format-List
