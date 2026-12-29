# Tests for scripts/lib/digest-publish-guard.ps1. Builds a temporary repository with no remote,
# so nothing can be published. Runs on Windows PowerShell 5.1 and PowerShell 7+.
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path (Join-Path (Join-Path $repoRoot 'scripts') 'lib') 'digest-publish-guard.ps1')
$utf8 = New-Object System.Text.UTF8Encoding($false)
$python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'python3' }
$failures = 0
function Assert-That {
    param([bool]$Condition, [string]$Name)
    if ($Condition) { Write-Host "[PASS] $Name" } else { Write-Host "[FAIL] $Name"; $script:failures++ }
}

$work = Join-Path ([System.IO.Path]::GetTempPath()) ("digest-guard-" + [guid]::NewGuid().ToString('N'))
$digests = Join-Path $work 'news-digests'
$scripts = Join-Path $work 'scripts'
New-Item -ItemType Directory -Force -Path $digests, $scripts | Out-Null
try {
    Copy-Item (Join-Path (Join-Path $repoRoot 'scripts') 'update-news-digest-index.py') $scripts
    $indexScript = Join-Path $scripts 'update-news-digest-index.py'
    $indexPath = Join-Path $digests 'index.json'
    $digest = Join-Path $digests 'digest-2026-01-02.md'
    [System.IO.File]::WriteAllText($digest, "# Digest`n**2026-01-02** | 1 stories | Auto-generated`n", $utf8)
    & $python -B $indexScript | Out-Null
    git -C $work init -q
    git -C $work config core.autocrlf false
    git -C $work add -A
    git -C $work -c user.name=guard-test -c user.email=guard-test@example.invalid commit -q -m baseline

    [System.IO.File]::WriteAllText($digest, "# Digest`n**2026-01-02** | 0 stories | Auto-generated`n", $utf8)
    Restore-EmptiedDigests -ProjectRoot $work
    & $python -B $indexScript | Out-Null
    Assert-That ((Get-Content -Raw $indexPath) -match 'digest-2026-01-02\.md') 'a published digest stays in the index when the router empties it'
    Assert-That (@(git -C $work diff --name-only HEAD).Count -eq 0) 'the published digest and index are unchanged'

    $fresh = Join-Path $digests 'digest-2026-01-03.md'
    [System.IO.File]::WriteAllText($fresh, "**2026-01-03** | 0 stories | Auto-generated`n", $utf8)
    Restore-EmptiedDigests -ProjectRoot $work
    & $python -B $indexScript | Out-Null
    Assert-That ((Test-Path $fresh) -and ((Get-Content -Raw $indexPath) -notmatch 'digest-2026-01-03\.md')) 'a new empty digest is left alone and not indexed'

    $refresh = [System.IO.File]::ReadAllText((Join-Path (Join-Path $repoRoot 'scripts') 'refresh-site-data.ps1'))
    $callAt = $refresh.IndexOf('Restore-EmptiedDigests -ProjectRoot')
    Assert-That ($callAt -ge 0 -and $callAt -lt $refresh.IndexOf('python scripts/update-news-digest-index.py')) 'refresh-site-data.ps1 restores before indexing'
}
finally { Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue }
if ($failures -gt 0) { exit 1 }
