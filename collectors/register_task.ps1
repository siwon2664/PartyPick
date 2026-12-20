# 수집기를 Windows 작업 스케줄러에 등록한다 (B 인수인계 3번 "다시 켜짐").
#
#   수집기마다 작업 하나: 로그인할 때 켜고, 5분마다 한 번 더 켜 본다. 이미 돌고 있으면 수집기가 잠금 파일을 보고
#   스스로 끝내므로 꺼졌을 때만 다시 살아난다. 관리자 권한은 필요 없다 (지금 사용자로 등록).
#
#   등록:  pwsh -ExecutionPolicy Bypass -File collectors\register_task.ps1                      (전부)
#          pwsh -ExecutionPolicy Bypass -File collectors\register_task.ps1 -Collectors player_counts
#          (PowerShell 7. 5.1의 powershell은 BOM 없는 UTF-8을 읽으면 한글이 깨진다)
#   해제:  Unregister-ScheduledTask -TaskName "PartyPick player_counts" -Confirm:$false

param([string[]]$Collectors = @("stream_viewers", "player_counts", "prices", "reviews", "twitch_chat", "new_apps", "kafka_shipper"))

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pyw = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pyw)) { throw ".venv가 없다. 먼저 py -3.12 -m venv .venv" }

$about = @{
    stream_viewers = "파티픽 방송 수집기 (Twitch, 치지직, SOOP 5분마다)"
    player_counts  = "파티픽 스팀 동접 수집기 (상위 50개 5분, 다음 500개 1시간, 나머지 매일 05:00)"
    prices         = "파티픽 스팀 가격 수집기 (매시 10분, 추천 후보 2.4만 개)"
    reviews        = "파티픽 스팀 리뷰 수집기 (10분마다, 동접 상위 550개)"
    twitch_chat    = "파티픽 Twitch 채팅 수 수집기 (IRC 상시, 채널 200개, 1분마다 채널별 메시지 수)"
    new_apps       = "파티픽 스팀 새 앱 수집기 (매일 05:30, 바뀌거나 새로 생긴 게임 목록)"
    kafka_shipper  = "파티픽 수집 파일을 Kafka로 보내기 (5초마다, 꺼져 있던 동안의 줄도 이어서)"
}

foreach ($c in $Collectors) {
    if (-not $about.ContainsKey($c)) { throw "모르는 수집기: $c" }
    $name = "PartyPick $c"
    $action = New-ScheduledTaskAction -Execute $pyw -Argument "-X utf8 -m collectors.$c" -WorkingDirectory $root
    $atLogon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $every5 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
    Register-ScheduledTask -TaskName $name -Action $action -Trigger @($atLogon, $every5) -Settings $settings `
        -Description $about[$c] -Force | Out-Null
    Get-ScheduledTask -TaskName $name | Select-Object TaskName, State
}
