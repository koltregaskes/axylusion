param(
    [switch]$RunSmokeTest,
    [switch]$SkipAList,
    [switch]$Publish,
    [int]$Port = 4173,
    # KOL-6327: refuse to publish if gallery.json loses items or unavailable flags.
    [ValidateRange(0, 50)]
    [double]$MaxGalleryDropPercent = 2
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot

# KOL-6327: gallery publish guard (fail-closed, baseline = freshly fetched origin/main).
. (Join-Path (Join-Path $PSScriptRoot 'lib') 'gallery-publish-guard.ps1')
. (Join-Path (Join-Path $PSScriptRoot 'lib') 'digest-publish-guard.ps1')

Push-Location $projectRoot
try {
    $step = 1
    $totalSteps = if ($RunSmokeTest) { 5 } else { 4 }
    if ($Publish) {
        $totalSteps++
    }

    Write-Host "[$step/$totalSteps] Rebuilding homepage gallery payload..."
    python scripts/rebuild-homepage-gallery.py
    if ($LASTEXITCODE -ne 0) {
        throw "Homepage gallery rebuild failed with exit code $LASTEXITCODE."
    }
    $step++

    Write-Host "[$step/$totalSteps] Updating news digest index..."
    Restore-EmptiedDigests -ProjectRoot $projectRoot
    python scripts/update-news-digest-index.py
    if ($LASTEXITCODE -ne 0) {
        throw "News digest index update failed with exit code $LASTEXITCODE."
    }
    $step++

    Write-Host "[$step/$totalSteps] Rendering scheduled news page..."
    python scripts/render-cinematic-site.py --page news
    if ($LASTEXITCODE -ne 0) {
        throw "News page render failed with exit code $LASTEXITCODE."
    }
    $step++

    # A-List acquisition, sync and ranked rendering are disabled (#615, #1508).
    # Keep -SkipAList for existing scheduler compatibility; both modes skip it.
    Write-Host "SKIP: A-List refresh disabled pending publishing permission (hub #615, #1508)."

    Write-Host "Generating search metadata, sitemap and RSS..."
    python scripts/build-seo.py
    if ($LASTEXITCODE -ne 0) { throw "SEO generation failed." }

    Write-Host "[$step/$totalSteps] Validating site..."
    $validateArgs = @('scripts/validate-site.py')
    if ($SkipAList) { $validateArgs += '--skip-alist' }
    python @validateArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Site validation failed with exit code $LASTEXITCODE."
    }
    $step++

    if ($RunSmokeTest) {
        Write-Host "[$step/$totalSteps] Running browser smoke tests..."
        powershell -ExecutionPolicy Bypass -File scripts/run-smoke-test.ps1 -Port $Port
        if ($LASTEXITCODE -ne 0) {
            throw "Browser smoke test failed with exit code $LASTEXITCODE."
        }
        $step++
    }

    if ($Publish) {
        Write-Host "[$step/$totalSteps] Publishing generated output..."
        Assert-GalleryNotShrunk -ProjectRoot $projectRoot -MaxDropPercent $MaxGalleryDropPercent
        $candidatePaths = @(
            "data",
            "news-digests",
            "news.html",
            "index.html",
            "gallery.html",
            "data/gallery-archive.json",
            "gallery.js",
            "sitemap.xml",
            "feed.xml"
        )
        $publishPaths = @($candidatePaths | Where-Object { Test-Path (Join-Path $projectRoot $_) })
        if ($publishPaths.Count -eq 0) {
            Write-Host "No publishable output paths found."
            return
        }

        $changes = @(git status --porcelain -- $publishPaths)
        if ($LASTEXITCODE -ne 0) {
            throw "git status failed with exit code $LASTEXITCODE."
        }

        if ($changes.Count -eq 0) {
            Write-Host "No generated output changes detected."
            return
        }

        # Name any image with no copy in our own storage. The deploy holds it back; the publish carries on.
        # Keep native stderr off the error stream: Windows PowerShell 5.1 turns redirected stderr into a
        # terminating error when ErrorActionPreference is Stop (matching lib/gallery-publish-guard.ps1).
        $oldGalleryCheckEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & python scripts/check-gallery-copies.py 2>&1 | ForEach-Object {
                if ($_ -is [System.Management.Automation.ErrorRecord]) {
                    Write-Host $_.ToString()
                } else {
                    Write-Host $_
                }
            }
            $galleryCheckExit = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $oldGalleryCheckEap
        }
        if ($galleryCheckExit -ne 0) {
            Write-Warning "Gallery copy check failed for the images named above; publishing the rest."
        }

        git add -- $publishPaths
        if ($LASTEXITCODE -ne 0) {
            throw "git add failed with exit code $LASTEXITCODE."
        }

        # Never publish a routed digest that reports 0 stories: unstage it, log it, carry on.
        $stagedDigests = @(git diff --cached --name-only -- "news-digests/*.md")
        foreach ($digestPath in $stagedDigests) {
            $digestFile = Join-Path $projectRoot $digestPath
            if ((Test-Path $digestFile) -and (Select-String -Path $digestFile -Pattern '^\*\*\d{4}-\d{2}-\d{2}\*\*\s*\|\s*0\s+stories\b' -Quiet)) {
                Write-Host "Skipping publish of empty digest (0 stories): $digestPath"
                git reset -q -- $digestPath
                if ($LASTEXITCODE -ne 0) {
                    throw "git reset failed for $digestPath with exit code $LASTEXITCODE."
                }
            }
        }

        $staged = @(git diff --cached --name-only)
        if ($LASTEXITCODE -ne 0) {
            throw "git diff failed with exit code $LASTEXITCODE."
        }

        if ($staged.Count -eq 0) {
            Write-Host "No staged generated output changes remain."
            return
        }

        $commitDate = Get-Date -Format "yyyy-MM-dd"
        git commit -m "chore: publish Axy Lusion refresh $commitDate [automated]"
        if ($LASTEXITCODE -ne 0) {
            throw "git commit failed with exit code $LASTEXITCODE."
        }

        git push origin main
        if ($LASTEXITCODE -ne 0) {
            throw "git push failed with exit code $LASTEXITCODE. The commit remains local."
        }

        $publishedCommit = git rev-parse --short HEAD
        Write-Host "Published generated output in commit $publishedCommit."
    }
}
finally {
    Pop-Location
}
