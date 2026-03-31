param(
    [string]$OutputZip = "workflowclinic_submission.zip"
)

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$repoRoot = Split-Path -Parent $PSScriptRoot
$outputPath = Join-Path $repoRoot $OutputZip
$stagingRoot = Join-Path $repoRoot ".submission_staging"
$packageRoot = Join-Path $stagingRoot "workflowclinic"

if (Test-Path $stagingRoot) {
    Remove-Item -LiteralPath $stagingRoot -Recurse -Force
}
if (Test-Path $outputPath) {
    Remove-Item -LiteralPath $outputPath -Force
}

New-Item -ItemType Directory -Path $packageRoot | Out-Null

$itemsToCopy = @(
    ".github",
    "samples",
    "scripts",
    "tests",
    "workflow_clinic",
    ".gitignore",
    "GA4GH Projects for GSoC 2026.docx",
    "pyproject.toml",
    "README.md"
)

foreach ($item in $itemsToCopy) {
    $source = Join-Path $repoRoot $item
    if (Test-Path $source) {
        Copy-Item -LiteralPath $source -Destination $packageRoot -Recurse -Force
    }
}

Get-ChildItem -LiteralPath $packageRoot -Recurse -Directory -Force |
    Where-Object { $_.Name -eq "__pycache__" } |
    Remove-Item -Recurse -Force

Get-ChildItem -LiteralPath $packageRoot -Recurse -Directory -Force |
    Where-Object { $_.Name -in @(".pytest_cache", ".mypy_cache", ".ruff_cache") } |
    Remove-Item -Recurse -Force

Get-ChildItem -LiteralPath $packageRoot -Recurse -File -Force |
    Where-Object { $_.Extension -eq ".pyc" } |
    Remove-Item -Force

if (Test-Path $outputPath) {
    Remove-Item -LiteralPath $outputPath -Force
}

$archive = [System.IO.Compression.ZipFile]::Open($outputPath, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    Get-ChildItem -LiteralPath $packageRoot -Recurse -File -Force | ForEach-Object {
        $entryName = $_.FullName.Substring($stagingRoot.Length + 1).Replace('\', '/')
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $archive,
            $_.FullName,
            $entryName,
            [System.IO.Compression.CompressionLevel]::Optimal
        ) | Out-Null
    }
}
finally {
    $archive.Dispose()
}

Remove-Item -LiteralPath $stagingRoot -Recurse -Force

Write-Output "Created submission package: $outputPath"
