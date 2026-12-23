# The news router can rewrite an already published digest with "0 stories". The publisher never
# commits that empty copy, so put the published one back before the index, news page and feed are
# built. Otherwise the index drops a digest that stays in the repository and validation fails.
$script:EmptyDigestPattern = '^\*\*\d{4}-\d{2}-\d{2}\*\*\s*\|\s*0\s+stories\b'

function Restore-EmptiedDigests {
    param([Parameter(Mandatory = $true)][string]$ProjectRoot)

    $changed = @(git -C $ProjectRoot diff --name-only HEAD -- 'news-digests/*.md')
    if ($LASTEXITCODE -ne 0) { throw "git diff failed with exit code $LASTEXITCODE." }

    foreach ($digestPath in $changed) {
        $digestFile = Join-Path $ProjectRoot $digestPath
        if (-not (Test-Path $digestFile)) { continue }
        if (-not (Select-String -Path $digestFile -Pattern $script:EmptyDigestPattern -Quiet)) { continue }

        $published = @(git -C $ProjectRoot show "HEAD:$digestPath")
        if ($LASTEXITCODE -ne 0) { throw "git show failed for $digestPath with exit code $LASTEXITCODE." }
        if (@($published | Where-Object { $_ -match $script:EmptyDigestPattern }).Count -gt 0) { continue }

        git -C $ProjectRoot checkout -q HEAD -- $digestPath
        if ($LASTEXITCODE -ne 0) { throw "git checkout failed for $digestPath with exit code $LASTEXITCODE." }
        Write-Host "Kept the published digest; the new copy reports 0 stories: $digestPath"
    }
}
