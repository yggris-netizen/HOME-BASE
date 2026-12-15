#requires -Version 7.0
param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$Module = "",
    [string]$Task = "",
    [string]$OutFile = "",
    [int]$MaxBytes = 120000,
    [switch]$NoClipboard
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
trap { Write-Output $_.Exception.Message; exit 1 }
$root = (Resolve-Path -LiteralPath $ProjectRoot).Path

$secretName = '^(?:\.env(?:\..+)?|.*secret.*|.*credential.*|id_rsa.*|.*\.pem|.*\.pfx|.*\.key)$'
# Known key formats only: not a full guarantee
$secretText = '(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_\-]{20,}|gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{30,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|AKIA[0-9A-Z]{16})|-----BEGIN [A-Z ]*PRIVATE KEY-----'
$skipDir = '[\\/](?:\.git|node_modules|__pycache__|\.pytest_cache|\.venv|venv|\.vs|\.vscode|\.idea|dist|build|bin|obj|target|_archive)[\\/]'
$textExt = '^(?:|\.(?:md|txt|py|js|ts|jsx|tsx|json|ya?ml|toml|ini|cfg|html|css|scss|sql|cs|java|kt|go|rs|php|rb|c|h|cpp|hpp|swift|vue|svelte|xml|csv|sh))$'

# Folder = inside modules/, or a top folder of the project
$scope = @("")
if ($Module) {
    $sub = if (Test-Path -LiteralPath (Join-Path $root "modules/$Module")) { "modules/$Module" } else { $Module }
    if ($Module -match '[\\/:*?"<>|]|^\.' -or -not (Test-Path -LiteralPath (Join-Path $root $sub) -PathType Container)) {
        throw "Unknown folder: $Module"
    }
    $scope = @("AGENTS.md", "STATUS.md", "HANDOFF.md", "contracts", "decisions", $sub)
}

$files = foreach ($inc in $scope) {
    $target = if ($inc) { Join-Path $root $inc } else { $root }
    if (Test-Path -LiteralPath $target) {
        Get-ChildItem -LiteralPath $target -Recurse -File -Force |
            Where-Object {
                $_.FullName.Substring($root.Length) -notmatch $skipDir -and
                $_.Extension -match $textExt -and
                $_.Name -notmatch '^(?:package-lock\.json|.*\.lock|\.gitignore|\.env(?:\..+)?)$'
            }
    }
}

$sb = New-Object System.Text.StringBuilder
[void]$sb.AppendLine(@'
=== PROJECT CONTEXT PACK ===
Ты работаешь над проектом по приложенным файлам. Соблюдай AGENTS.md и контракты.

Формат ответа:
1. Весь ответ с изменениями — в ОДНОМ блоке кода, ограниченном четырьмя обратными кавычками.
2. Только изменённые и новые файлы, каждый ЦЕЛИКОМ (без сокращений и пропусков):
--- FILE: папка/файл ---
<полное содержимое>
--- END FILE: папка/файл ---
3. Нельзя менять: AGENTS.md, contracts/, tools/, скрипты .cmd .bat .ps1.
4. contracts/ не менять. Если контракт мешает, объясни это словами и остановись.
5. Язык, версии и библиотеки бери из AGENTS.md и существующего кода; новых зависимостей не добавляй.
6. Для нового кода добавь тесты.
7. HANDOFF.md: сохрани все прежние строки без изменений и допиши новые в конец.
8. Не выдумывай модули, классы и поля: используй только то, что есть в файлах ниже.
   Если файлов ниже нет или их не хватает, не пиши код, а сообщи об этом.
'@)
[void]$sb.AppendLine("")

$count = 0
foreach ($f in $files) {
    $rel = $f.FullName.Substring($root.Length).TrimStart('\', '/').Replace('\', '/')
    if ($f.Name -match $secretName) { Write-Output "SKIPPED secret-like file: $rel"; continue }
    $content = "$(Get-Content -LiteralPath $f.FullName -Raw -Encoding utf8)"
    if ($content -cmatch $secretText) { throw "BLOCKED: key-like string inside: $rel" }
    [void]$sb.AppendLine("--- FILE: $rel ---")
    [void]$sb.AppendLine($content.TrimEnd("`r", "`n"))
    [void]$sb.AppendLine("--- END FILE: $rel ---")
    [void]$sb.AppendLine("")
    $count++
}

# Task goes last: a truncated paste loses it, and the model reads it after the files
[void]$sb.AppendLine("=== ФАЙЛЫ ЗАКОНЧИЛИСЬ: $count ===")
[void]$sb.AppendLine("Первой строкой ответа, до блока кода, напиши: ФАЙЛОВ ПОЛУЧЕНО: <число файлов, содержимое которых ты видишь выше>.")
if ($Task) { [void]$sb.AppendLine("`nЗАДАЧА: $Task") }
$payload = $sb.ToString()
if ($payload -cmatch $secretText) { throw "BLOCKED: key-like string in task text" }
$bytes = [System.Text.Encoding]::UTF8.GetByteCount($payload)
if ($bytes -gt $MaxBytes) { throw "PACK TOO LARGE: $bytes bytes > $MaxBytes. Use -Module or raise -MaxBytes." }
$info = "$count files, $bytes bytes, ~$([int]($payload.Length / 3)) tokens"

if ($OutFile) {
    $out = [System.IO.Path]::GetFullPath($OutFile, $root)
    [System.IO.File]::WriteAllText($out, $payload, (New-Object System.Text.UTF8Encoding($false)))
    Write-Output "PACK WRITTEN: $out ($info)"
}
if (-not $NoClipboard) {
    Set-Clipboard -Value $payload
    Write-Output "PACK COPIED TO CLIPBOARD ($info)"
}
