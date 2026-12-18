<#
.SYNOPSIS
Registers Windows scheduled stack-health monitoring and logon Docker recovery tasks
for MonthlyBankQR personal Windows PC local HTTPS hosting.
#>
param(
    [string]$MonitorTaskName = "MonthlyBankQR_Stack_Health_Monitor",
    [string]$StartupTaskName = "MonthlyBankQR_PC_Boot_Recovery",
    [string]$BaseUrl = "https://monthlybankqr.home.arpa"
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"
$MonitorScript = Join-Path $RepoRoot "scripts\monitor_stack.py"
$RecoveryScript = Join-Path $RepoRoot "scripts\pc_boot_recovery.ps1"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Python venv not found at $PythonExe"
    exit 1
}
if (-not (Test-Path $RecoveryScript)) {
    Write-Error "Recovery script not found at $RecoveryScript"
    exit 1
}

# 1. Stack Health Monitor every 5 minutes over verified HTTPS + all 5 containers
$MonitorAction = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$MonitorScript`" --base-url $BaseUrl" -WorkingDirectory $RepoRoot
$MonitorTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$MonitorSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $MonitorTaskName -Action $MonitorAction -Trigger $MonitorTrigger -Settings $MonitorSettings -Description "5-minute HTTPS and 5-container health monitor for MonthlyBankQR on personal PC" -Force | Out-Null

# 2. Logon recovery task: waits for Docker Desktop, ensures both Compose files are up, checks 5/5 health & 1 scheduler worker
$BootAction = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$RecoveryScript`"" -WorkingDirectory $RepoRoot
$BootTrigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$BootSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $StartupTaskName -Action $BootAction -Trigger $BootTrigger -Settings $BootSettings -Description "Post-logon Docker daemon wait, local HTTPS stack recovery, and health check for MonthlyBankQR" -Force | Out-Null

Write-Output "Registered '$MonitorTaskName' (every 5m) and '$StartupTaskName' (AtLogOn for $env:USERNAME) cleanly."
