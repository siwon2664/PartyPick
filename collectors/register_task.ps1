# 방송 수집기를 Windows 작업 스케줄러에 등록한다 (B 인수인계 3번 "다시 켜짐").
#
#   로그인할 때 켜고, 5분마다 한 번 더 켜 본다. 이미 돌고 있으면 수집기가 잠금 파일을 보고 스스로 끝내므로
#   꺼졌을 때만 다시 살아난다. 관리자 권한은 필요 없다 (지금 사용자로 등록).
#
#   등록:  pwsh -ExecutionPolicy Bypass -File collectors\register_task.ps1
#          (PowerShell 7. 5.1의 powershell은 BOM 없는 UTF-8을 읽으면 한글이 깨진다)
#   해제:  Unregister-ScheduledTask -TaskName "PartyPick stream_viewers" -Confirm:$false

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pyw = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pyw)) { throw ".venv가 없다. 먼저 py -3.12 -m venv .venv" }

$name = "PartyPick stream_viewers"
$action = New-ScheduledTaskAction -Execute $pyw -Argument "-X utf8 -m collectors.stream_viewers" -WorkingDirectory $root
$atLogon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$every5 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($atLogon, $every5) -Settings $settings `
    -Description "파티픽 방송 수집기 (Twitch, 치지직, SOOP 5분마다)" -Force | Out-Null
Get-ScheduledTask -TaskName $name | Select-Object TaskName, State
