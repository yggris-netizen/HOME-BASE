#requires -Version 7.0
param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$InputFile = "",
    [switch]$FromClipboard,
    [switch]$Apply
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
trap { Write-Output $_.Exception.Message; exit 1 }
$root = (Resolve-Path -LiteralPath $ProjectRoot).Path

if ($InputFile) {
    $raw = Get-Content -LiteralPath ([System.IO.Path]::GetFullPath($InputFile, $root)) -Raw -Encoding utf8
}
elseif ($FromClipboard) {
    $raw = Get-Clipboard -Raw
}
else {
    throw "Specify -InputFile <path> or -FromClipboard."
}
if ([string]::IsNullOrWhiteSpace($raw)) { throw "Input is empty." }
$raw = $raw.Replace("`r", "")

$blocks = [regex]::Matches($raw, '(?ms)^--- FILE:[ \t]*([^\n]+?)[ \t]*---[ \t]*\n(.*?)^--- END FILE:[ \t]*\1[ \t]*---')
$headers = [regex]::Matches($raw, '(?m)^--- FILE:').Count
if ($blocks.Count -eq 0) { throw "No '--- FILE: path ---' blocks found." }
if ($blocks.Count -ne $headers) {
    throw "INCOMPLETE ANSWER: $headers file headers, $($blocks.Count) complete blocks. Nothing written."
}

$secretName = '(?:^|/)(?:\.env(?:\..+)?|[^/]*secret[^/]*|[^/]*credential[^/]*|id_rsa[^/]*|[^/]*\.pem|[^/]*\.pfx|[^/]*\.key)$'
$seen = @{}
$plan = foreach ($b in $blocks) {
    $rel = $b.Groups[1].Value.Trim().Replace('\', '/')
    # no absolute paths, '..', drive or stream colons, short names, trailing dots or spaces
    $badSegment = $rel.Split('/') | Where-Object { $_ -eq "" -or $_ -match '[:~*?"<>|]|[. ]$' }
    if ($badSegment) { throw "UNSAFE PATH: '$rel'. Nothing written." }
    # deny list: rules, contracts, tools, git internals and anything Windows can launch
    $denied = $rel -match '^@' -or
        $rel -match '(?:^|/)AGENTS\.md$' -or
        $rel -match '^(?:contracts|tools)/' -or
        $rel -match '(?:^|/)(?:\.git|\.vscode|_archive)(?:/|$)' -or
        $rel -match '\.(?:cmd|bat|ps1|psm1|vbs|wsf|exe|dll|com|scr|lnk|msi|reg|lock)$' -or
        $rel -match $secretName
    if ($denied) { throw "PROTECTED PATH: '$rel'. Nothing written." }
    if ($seen.ContainsKey($rel.ToLower())) { throw "DUPLICATE FILE: '$rel'. Nothing written." }
    $seen[$rel.ToLower()] = $true

    $dest = Join-Path $root $rel
    $text = $b.Groups[2].Value.TrimEnd("`n")
    if ($text) { $text += "`n" }
    [PSCustomObject]@{ Rel = $rel; Dest = $dest; Text = $text; Existed = Test-Path -LiteralPath $dest }
}

# HANDOFF.md: dated log entries are append-only, header lines may change
foreach ($p in $plan | Where-Object { $_.Rel -eq "HANDOFF.md" -and $_.Existed }) {
    $newLines = $p.Text -split "`n" | ForEach-Object { $_.TrimEnd() }
    $lost = @(Get-Content -LiteralPath $p.Dest -Encoding utf8 |
        Where-Object { $_ -match '^- \d{4}-\d{2}-\d{2}:' -and $newLines -cnotcontains $_.TrimEnd() })
    if ($lost.Count) { throw "HANDOFF.md: $($lost.Count) log entry(ies) lost. Nothing written." }
}

Write-Output "PLAN ($(@($plan).Count) files):"
foreach ($p in $plan) {
    $new = ($p.Text -split "`n").Count - 1
    if ($p.Existed) {
        $old = @(Get-Content -LiteralPath $p.Dest -Encoding utf8).Count
        Write-Output "  UPDATE $($p.Rel) (lines: $old -> $new)"
    }
    else {
        Write-Output "  CREATE $($p.Rel) (lines: $new)"
    }
}
if (-not $Apply) {
    Write-Output "Пока ничего не записано. Проверьте список и нажмите Применить."
    exit 0
}

# Backup is always kept
$backup = Join-Path $root ("_archive/apply-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss-fff"))
$utf8 = New-Object System.Text.UTF8Encoding($false)
foreach ($p in $plan) {
    if ($p.Existed) {
        $copy = Join-Path $backup $p.Rel
        New-Item -ItemType Directory -Path (Split-Path -Parent $copy) -Force | Out-Null
        Copy-Item -LiteralPath $p.Dest -Destination $copy
    }
    New-Item -ItemType Directory -Path (Split-Path -Parent $p.Dest) -Force | Out-Null
    [System.IO.File]::WriteAllText($p.Dest, $p.Text, $utf8)
}
Write-Output "APPLIED $(@($plan).Count) files."
if (Test-Path -LiteralPath $backup) { Write-Output "Backup: $backup" }

& (Join-Path $PSScriptRoot "check.ps1") -ProjectRoot $root
exit $LASTEXITCODE
