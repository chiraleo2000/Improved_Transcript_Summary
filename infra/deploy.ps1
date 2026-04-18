<#
    infra/deploy.ps1 — provisions Improved_Transcript_Summary on Azure, then
    bootstraps .env.improved, builds the Docker stack, and runs a health check.

    Prereqs:
      - Azure CLI logged in (az login)
      - Docker Desktop running
    Usage:
      pwsh -File .\infra\deploy.ps1
#>

[CmdletBinding()]
param(
    [string]$SubscriptionName = 'Visual Studio Enterprise Subscription – Chirapath.s',
    [string]$ResourceGroup    = 'Improved_Transcript_Summary',
    [string]$PrimaryLocation  = 'southeastasia',
    [string]$BackupLocation   = 'eastasia',
    [switch]$SkipAzure,       # skip provisioning; reuse existing outputs
    [switch]$SkipDocker,      # skip docker compose build/up
    [switch]$UseLocalPostgres # keep using the docker-compose postgres service instead of Azure PG
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$here       = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectDir = Split-Path -Parent $here
$envFile    = Join-Path $projectDir '.env.improved'
$bicepMain  = Join-Path $here 'main.bicep'
$outputsJson= Join-Path $here 'deploy.outputs.json'
$pgSecretFile = Join-Path $here 'deploy.pg.secret'  # cached admin password (gitignored)

function Write-Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function New-RandomSecret([int]$bytes = 48) {
    $b = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    [Convert]::ToBase64String($b)
}
function New-FernetKey {
    $b = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    [Convert]::ToBase64String($b).Replace('+','-').Replace('/','_')
}
function New-PgPassword {
    # Must satisfy Azure Postgres complexity: upper+lower+digit, 8-128 chars.
    $raw  = New-RandomSecret 24
    return ($raw -replace '[^A-Za-z0-9]','') + 'Aa1!'
}

# ---------------------------------------------------------------------------
# 1) Azure provisioning
# ---------------------------------------------------------------------------
if (-not $SkipAzure) {
    Write-Step "Selecting Azure subscription: $SubscriptionName"
    az account set --subscription $SubscriptionName | Out-Null
    $acct = az account show -o json | ConvertFrom-Json
    Write-Host "  → $($acct.name) [$($acct.id)]"

    $deployer = az ad signed-in-user show --query id -o tsv
    if (-not $deployer) { throw 'Could not resolve signed-in user object id.' }

    # Stable pg admin password per deployment workstation (idempotent reruns).
    if (-not (Test-Path $pgSecretFile)) {
        New-PgPassword | Set-Content -Path $pgSecretFile -Encoding ascii -NoNewline
    }
    $pgAdminPassword = (Get-Content $pgSecretFile -Raw).Trim()

    Write-Step "Submitting subscription-scoped deployment (RG will be created)"
    $deployName = "its-$(Get-Date -Format 'yyyyMMddHHmmss')"
    az deployment sub create `
        --name $deployName `
        --location $PrimaryLocation `
        --template-file $bicepMain `
        --parameters `
            rgName=$ResourceGroup `
            primaryLocation=$PrimaryLocation `
            backupLocation=$BackupLocation `
            deployerObjectId=$deployer `
            pgAdminPassword=$pgAdminPassword `
        --output json | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Azure deployment '$deployName' failed (exit $LASTEXITCODE). Aborting." }

    Write-Step 'Fetching deployment outputs'
    $raw = az deployment sub show --name $deployName --query properties.outputs -o json
    $raw | Set-Content -Path $outputsJson -Encoding utf8
} else {
    Write-Step 'Skipping Azure provisioning (--SkipAzure)'
    if (-not (Test-Path $outputsJson)) { throw "Missing cached $outputsJson; cannot --SkipAzure." }
    if (-not (Test-Path $pgSecretFile)) { throw "Missing cached $pgSecretFile; cannot --SkipAzure." }
    $pgAdminPassword = (Get-Content $pgSecretFile -Raw).Trim()
}

$outputs = Get-Content $outputsJson -Raw | ConvertFrom-Json

# ---------------------------------------------------------------------------
# 2) Pull keys (OpenAI, Speech)
# ---------------------------------------------------------------------------
Write-Step 'Retrieving service keys'
$openAiName  = ($outputs.openAiEndpoint.value   -replace '^https://','' -replace '\..*','')
$speechPri   = ($outputs.speechPrimaryEndpoint.value -replace '^https://','' -replace '\..*','')
$speechBak   = ($outputs.speechBackupEndpoint.value  -replace '^https://','' -replace '\..*','')

$openAiKey    = az cognitiveservices account keys list -g $ResourceGroup -n $openAiName   --query key1 -o tsv
$speechKeyPri = az cognitiveservices account keys list -g $ResourceGroup -n $speechPri    --query key1 -o tsv
$speechKeyBak = az cognitiveservices account keys list -g $ResourceGroup -n $speechBak    --query key1 -o tsv

# Build the POSTGRES_URL. For local docker-compose development, point at the
# bundled postgres container. For cloud mode, point at the provisioned flexible
# server (sslmode=require is enforced by Azure).
if ($UseLocalPostgres) {
    $postgresUrl = 'postgresql+asyncpg://its:its@postgres:5432/its'
} else {
    $pgHost = $outputs.postgresHost.value
    $pgUser = $outputs.postgresUser.value
    $pgDb   = $outputs.postgresDatabase.value
    $pgPassEnc = [Uri]::EscapeDataString($pgAdminPassword)
    $postgresUrl = "postgresql+asyncpg://${pgUser}:${pgPassEnc}@${pgHost}:5432/${pgDb}?ssl=true"
}

# ---------------------------------------------------------------------------
# 3) Write .env.improved
# ---------------------------------------------------------------------------
Write-Step "Writing $envFile"
$jwtSecret    = New-RandomSecret
$jwtAdmin     = New-RandomSecret
$fernetKey    = New-FernetKey
$passwordSalt = New-RandomSecret 24
$adminPass    = New-RandomSecret 18

$envBody = @"
# Generated by infra/deploy.ps1 at $(Get-Date -Format o)
# -- Core infra --------------------------------------------------------------
POSTGRES_URL=$postgresUrl
REDIS_URL=redis://redis:6379/0

# -- Auth --------------------------------------------------------------------
JWT_SECRET=$jwtSecret
JWT_ADMIN_SECRET=$jwtAdmin
JWT_ALGO=HS256
ACCESS_TTL_MIN=60
FERNET_KEY=$fernetKey
PASSWORD_SALT=$passwordSalt
COOKIE_SECURE=false

# -- Admin bootstrap ---------------------------------------------------------
ADMIN_BOOTSTRAP_EMAIL=admin@improved-transcript.local
ADMIN_BOOTSTRAP_PASSWORD=$adminPass

# -- Azure: Key Vault --------------------------------------------------------
USE_KEY_VAULT=false
AZURE_KEY_VAULT_URL=$($outputs.keyVaultUri.value)

# -- Azure: Speech (ASR API) ------------------------------------------------
AZURE_SPEECH_KEY=$speechKeyPri
AZURE_SPEECH_KEY_BACKUP=$speechKeyBak
AZURE_REGION=$($outputs.speechPrimaryRegion.value)
AZURE_REGION_BACKUP=$($outputs.speechBackupRegion.value)
AZURE_SPEECH_KEY_ENDPOINT=$($outputs.speechPrimaryEndpoint.value)
AZURE_SPEECH_KEY_ENDPOINT_BACKUP=$($outputs.speechBackupEndpoint.value)

# -- Azure: OpenAI API (gpt-5-nano) -----------------------------------------
AZURE_OPENAI_ENDPOINT=$($outputs.openAiEndpoint.value)
AZURE_OPENAI_KEY=$openAiKey
AZURE_OPENAI_DEPLOYMENT=$($outputs.openAiDeployment.value)
AZURE_OPENAI_API_VERSION=2025-04-01-preview

# -- Whisper / Pyannote ------------------------------------------------------
WHISPER_TYPHOON_PATH=/models/typhoon-whisper-v3
WHISPER_THONBURIAN_PATH=/models/thonburian-whisper-medium
PYANNOTE_HF_TOKEN=

# -- GPU ---------------------------------------------------------------------
REQUIRE_GPU=false

# -- Audio processing / uploads ---------------------------------------------
DEFAULT_AUDIO_PROCESSING=advanced
TARGET_LOUDNESS_DBFS=-20.0
NOISE_REDUCTION_STRENGTH=0.8
UPLOAD_MAX_SIZE_MB=500

# -- Portals -----------------------------------------------------------------
USER_PORTAL_URL=/app
ADMIN_PORTAL_URL=/admin
CORS_ALLOW_ORIGINS=["*"]
ALLOWED_LANGS={"th-TH":"Thai","en-US":"English (US)"}

# -- Observability -----------------------------------------------------------
APPLICATIONINSIGHTS_CONNECTION_STRING=$($outputs.appInsightsConnection.value)

# -- ASR device routing (per-engine) ----------------------------------------
# cuda | xpu (Intel Arc / iGPU via OpenVINO) | npu (Intel NPU) | cpu
ASR_TYPHOON_DEVICE=cuda
ASR_THONBURIAN_DEVICE=cuda

# OpenVINO IR model dirs (for xpu/npu). Export with:
#   optimum-cli export openvino --model <hf-id> --task automatic-speech-recognition <out-dir>
WHISPER_TYPHOON_OV_PATH=/models/typhoon-whisper-v3-ov
WHISPER_THONBURIAN_OV_PATH=/models/thonburian-whisper-medium-ov
"@

Set-Content -Path $envFile -Value $envBody -Encoding utf8
Write-Host "  → wrote $envFile ($(($envBody -split "`n").Count) lines)"

# ---------------------------------------------------------------------------
# 4) Docker build + up
# ---------------------------------------------------------------------------
if (-not $SkipDocker) {
    Push-Location $projectDir
    try {
        Write-Step 'docker compose build'
        docker compose build
        Write-Step 'docker compose up -d'
        docker compose up -d
        Write-Step 'Waiting 10s for API warmup...'
        Start-Sleep -Seconds 10
        Write-Step 'Running Alembic migrations'
        docker compose exec -T api alembic upgrade head
    } finally {
        Pop-Location
    }
}

# ---------------------------------------------------------------------------
# 5) Health check
# ---------------------------------------------------------------------------
$healthScript = Join-Path $projectDir 'scripts/healthcheck.ps1'
if (Test-Path $healthScript) {
    Write-Step 'Running healthcheck.ps1'
    & $healthScript
} else {
    Write-Warning "Healthcheck script not found: $healthScript"
}

Write-Host "`n✔  Deployment complete." -ForegroundColor Green
Write-Host "    Admin login : admin@improved-transcript.local / $adminPass"
Write-Host "    User portal : http://localhost:8000/app"
Write-Host "    Admin portal: http://localhost:8000/admin"
