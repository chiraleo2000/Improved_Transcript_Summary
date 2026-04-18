<#
    scripts/healthcheck.ps1 — smoke test for the local stack.
#>
[CmdletBinding()]
param(
    [string]$BaseUrl = 'http://localhost:8000'
)
$ErrorActionPreference = 'Stop'

function Test-Endpoint($path, [int]$expected = 200) {
    $url = "$BaseUrl$path"
    try {
        $resp = Invoke-WebRequest -Uri $url -Method GET -UseBasicParsing -TimeoutSec 10
        if ($resp.StatusCode -eq $expected) {
            Write-Host ("  ✔ {0,-40} {1}" -f $path, $resp.StatusCode) -ForegroundColor Green
            return $true
        }
        Write-Host ("  ✘ {0,-40} {1} (expected {2})" -f $path, $resp.StatusCode, $expected) -ForegroundColor Red
        return $false
    } catch {
        Write-Host ("  ✘ {0,-40} ERROR: {1}" -f $path, $_.Exception.Message) -ForegroundColor Red
        return $false
    }
}

Write-Host "`nHealth check @ $BaseUrl" -ForegroundColor Cyan
$results = @(
    (Test-Endpoint '/health'),
    (Test-Endpoint '/docs'),
    (Test-Endpoint '/app'        302),  # redirect to login when unauth
    (Test-Endpoint '/admin'      302)
)

if ($results -contains $false) {
    Write-Host "`n✘ Some checks failed." -ForegroundColor Red
    exit 1
}
Write-Host "`n✔ All checks passed." -ForegroundColor Green
