<#
.SYNOPSIS
Waits for Docker Desktop daemon readiness after Windows logon, ensures the MonthlyBankQR
local HTTPS production stack is running cleanly with both Compose files, and verifies
all 5 container health checks and single-instance scheduler protection.
#>
param(
    [int]$DockerWaitSeconds = 120,
    [int]$HealthWaitSeconds = 90
)

$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $RepoRoot "logs"
$LogFile = Join-Path $LogDir "recovery.log"
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null

function Write-RecoveryLog {
    param([string]$Level, [string]$Message)
    $ts = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    $entry = "$ts [$Level] $Message"
    Add-Content -Path $LogFile -Value $entry -Encoding UTF8
    Write-Output $entry
}

try {
    # 1. Wait for Docker Desktop / Docker daemon readiness
    $dockerReady = $false
    $deadline = (Get-Date).AddSeconds($DockerWaitSeconds)
    while ((Get-Date) -lt $deadline) {
        cmd /c "docker info >nul 2>nul"
        if ($LASTEXITCODE -eq 0) {
            $dockerReady = $true
            break
        }
        Start-Sleep -Seconds 5
    }

    if (-not $dockerReady) {
        Write-RecoveryLog "FAILURE" "Docker daemon did not become ready within ${DockerWaitSeconds}s."
        exit 1
    }
    Write-RecoveryLog "INFO" "Docker daemon is ready."

    # 2. Start or reconcile complete production stack using BOTH Compose files (never recreate volumes or build)
    $composeProd = Join-Path $RepoRoot "docker-compose.prod.yml"
    $composeHttps = Join-Path $RepoRoot "docker-compose.prod.local-https.override.yml"
    $upOut = cmd /c "docker compose -f `"$composeProd`" -f `"$composeHttps`" up -d --no-build 2>&1"
    if ($LASTEXITCODE -ne 0) {
        Write-RecoveryLog "FAILURE" "docker compose up -d failed: $($upOut -join ' ')"
        exit 1
    }

    # 3. Verify all 5 production services become healthy
    $required = @(
        "monthlybankqr_postgres_prod",
        "monthlybankqr_redis_prod",
        "monthlybankqr_backend_prod",
        "monthlybankqr_scheduler_prod",
        "monthlybankqr_frontend_prod"
    )
    $allHealthy = $false
    $healthDeadline = (Get-Date).AddSeconds($HealthWaitSeconds)
    while ((Get-Date) -lt $healthDeadline) {
        $unhealthy = @()
        foreach ($name in $required) {
            $status = (cmd /c "docker inspect --format `"{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}`" $name 2>nul").Trim()
            if ($LASTEXITCODE -ne 0 -or ($status -ne "running|healthy" -and $status -ne "running|none")) {
                $unhealthy += "$name($status)"
            }
        }
        if ($unhealthy.Count -eq 0) {
            $allHealthy = $true
            break
        }
        Start-Sleep -Seconds 3
    }

    if (-not $allHealthy) {
        Write-RecoveryLog "FAILURE" "Not all services became healthy within ${HealthWaitSeconds}s: $($unhealthy -join ', ')"
        exit 1
    }

    # 4. Verify single-instance scheduler worker process
    $schedOut = cmd /c "docker top monthlybankqr_scheduler_prod 2>&1"
    $schedProcs = ($schedOut | Select-String "app\.worker").Count
    if ($schedProcs -ne 1) {
        Write-RecoveryLog "WARNING" "Expected 1 scheduler worker process, found $schedProcs."
    }

    Write-RecoveryLog "SUCCESS" "All 5 MonthlyBankQR HTTPS production containers healthy (scheduler_workers=$schedProcs)."
    exit 0
}
catch {
    Write-RecoveryLog "FAILURE" "PC boot recovery exception: $($_.Exception.Message)"
    exit 1
}
