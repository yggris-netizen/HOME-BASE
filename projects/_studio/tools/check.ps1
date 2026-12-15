param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [switch]$UpdateContracts
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$failures = New-Object System.Collections.Generic.List[string]

$requiredPaths = @("AGENTS.md", "STATUS.md", "HANDOFF.md")
foreach ($rel in $requiredPaths) {
    $full = Join-Path $ProjectRoot $rel
    if (-not (Test-Path -LiteralPath $full)) {
        $failures.Add("Missing required path: $rel")
    }
}

$secretFiles = Get-ChildItem -Path $ProjectRoot -Force -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object {
        $_.Name -match '^(?:\.env(?:\..+)?|.*secret.*|.*credential.*|id_rsa.*|.*\.pem|.*\.pfx|.*\.key)$' -and
        $_.Name -notmatch '^\.env\.example$'
    }
foreach ($sf in $secretFiles) {
    if ($sf.FullName -match '[\\/]node_modules[\\/]') { continue }
    git -C $ProjectRoot check-ignore -q -- $sf.FullName 2>$null
    if ($LASTEXITCODE -eq 0) { continue }
    $failures.Add("Forbidden secret-like file present in project: $($sf.FullName)")
}

$modulesDir = Join-Path $ProjectRoot "modules"
if (Test-Path -LiteralPath $modulesDir) {
    foreach ($mod in Get-ChildItem -Path $modulesDir -Directory) {
        if (-not (Test-Path -LiteralPath (Join-Path $mod.FullName "AGENTS.md"))) {
            $failures.Add("Module '$($mod.Name)' is missing AGENTS.md")
        }

        # Module tests: code without tests, failing tests or zero tests are failures
        $code = @(Get-ChildItem -LiteralPath $mod.FullName -Recurse -File -Filter *.py)
        if ($code.Count -eq 0) { continue }

        if (-not (Test-Path -LiteralPath (Join-Path $mod.FullName "tests"))) {
            $failures.Add("Module '$($mod.Name)' has code but no tests")
            continue
        }

        Push-Location -LiteralPath $ProjectRoot
        try {
            $ErrorActionPreference = "Continue"
            $output = & py -3.11 -B -m unittest discover -s "modules/$($mod.Name)/tests" 2>&1 | Out-String
            $exitCode = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = "Stop"
            Pop-Location
        }

        if ($exitCode -ne 0) {
            Write-Output $output
            $failures.Add("Module '$($mod.Name)': tests failed")
        }
        elseif ($output -match 'Ran 0 tests') {
            $failures.Add("Module '$($mod.Name)': no tests were run")
        }
        else {
            $count = [regex]::Match($output, 'Ran (\d+) test').Groups[1].Value
            Write-Output "tests OK: $($mod.Name) ($count)"
        }
    }
}

# Projects without modules/: root tests/ folder; any project: own test.cmd
function Invoke-Tests([string]$title, [scriptblock]$command) {
    Push-Location -LiteralPath $ProjectRoot
    try {
        $ErrorActionPreference = "Continue"
        $output = & $command 2>&1 | Out-String
        $code = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = "Stop"
        Pop-Location
    }
    if ($code -ne 0) { Write-Output $output; $failures.Add("$title failed") }
    else { Write-Output "$title OK" }
}
if (-not (Test-Path -LiteralPath $modulesDir) -and (Test-Path -Path (Join-Path $ProjectRoot "tests/*.py"))) {
    Invoke-Tests "tests" { & py -3.11 -B -m unittest discover -s tests }
}
if (Test-Path -LiteralPath (Join-Path $ProjectRoot "test.cmd")) {
    Invoke-Tests "test.cmd" { & cmd /c test.cmd }
}

# Contract lock: any change of contracts/*.md fails until confirmed with -UpdateContracts
$contractsDir = Join-Path $ProjectRoot "contracts"
if (Test-Path -LiteralPath $contractsDir) {
    $lockFile = Join-Path $contractsDir "contracts.lock"
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $current = [ordered]@{}
    foreach ($c in Get-ChildItem -LiteralPath $contractsDir -File -Filter *.md | Sort-Object Name) {
        # CR removed so that CRLF/LF conversion by git does not change the hash
        $text = [System.IO.File]::ReadAllText($c.FullName).Replace("`r", "")
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($text)
        $current[$c.Name] = [System.BitConverter]::ToString($sha.ComputeHash($bytes)).Replace("-", "").ToLower()
    }

    if ($UpdateContracts) {
        $lines = @($current.Keys | ForEach-Object { "$($current[$_])  $_" })
        Set-Content -LiteralPath $lockFile -Value $lines -Encoding ascii
        Write-Output "contracts.lock updated ($($lines.Count))"
    }

    if (-not (Test-Path -LiteralPath $lockFile)) {
        $failures.Add("Missing contracts/contracts.lock (create: tools\check.ps1 -UpdateContracts)")
    }
    else {
        $locked = @{}
        foreach ($line in Get-Content -LiteralPath $lockFile) {
            if ($line -match '^([0-9a-f]{64})  (.+)$') { $locked[$Matches[2]] = $Matches[1] }
        }
        foreach ($name in $current.Keys) {
            if (-not $locked.ContainsKey($name)) { $failures.Add("Contract not locked: $name") }
            elseif ($locked[$name] -ne $current[$name]) { $failures.Add("Contract changed: $name") }
        }
        foreach ($name in $locked.Keys) {
            if (-not $current.Contains($name)) { $failures.Add("Contract removed: $name") }
        }
    }
}

# Handoff: any uncommitted change requires an updated HANDOFF.md
$work = git -C $ProjectRoot status --porcelain --untracked-files=all -- . ':(exclude)HANDOFF.md' 2>$null
if ($work -and -not (git -C $ProjectRoot status --porcelain -- HANDOFF.md 2>$null)) {
    $failures.Add("HANDOFF.md not updated: add what was done and what is next")
}

if ($failures.Count -gt 0) {
    Write-Output "CHECK FAILED ($($failures.Count)):"
    $failures | ForEach-Object { Write-Output "  - $_" }
    exit 1
}

Write-Output "CHECK OK: $ProjectRoot"
exit 0
