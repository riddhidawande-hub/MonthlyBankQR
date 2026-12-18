<#
.SYNOPSIS
Registers Windows Scheduled Tasks for MonthlyBankQR daily PostgreSQL backups (30-day retention)
and weekly isolated restore verification.
#>
param(
    [string]$TaskName = "MonthlyBankQR_Daily_Postgres_Backup",
    [string]$RestoreTaskName = "MonthlyBankQR_Weekly_Restore_Verify",
    [string]$RunAt = "02:00",
    [string]$RestoreRunAt = "02:30"
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"
$BackupScript = Join-Path $RepoRoot "scripts\backup_postgres.py"
$RestoreScript = Join-Path $RepoRoot "scripts\test_restore_temp_db.py"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Python venv not found at $PythonExe"
    exit 1
}

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$BackupScript`"" -WorkingDirectory $RepoRoot
$Trigger = New-ScheduledTaskTrigger -Daily -At $RunAt
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "Daily PostgreSQL backup with SHA-256 verification and 30-day retention for MonthlyBankQR" -Force | Out-Null

$RestoreAction = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$RestoreScript`"" -WorkingDirectory $RepoRoot
$RestoreTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At $RestoreRunAt
Register-ScheduledTask -TaskName $RestoreTaskName -Action $RestoreAction -Trigger $RestoreTrigger -Settings $Settings -Description "Weekly isolated PostgreSQL backup restore verification for MonthlyBankQR" -Force | Out-Null

Write-Output "Registered scheduled tasks '$TaskName' (daily $RunAt) and '$RestoreTaskName' (Sundays $RestoreRunAt)."
