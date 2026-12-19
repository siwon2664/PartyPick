# 로그인할 때 Docker Desktop을 켜는 작업을 Windows 작업 스케줄러에 등록한다 (B 인수인계 4번 "절전과 재시작").
#
#   컨테이너는 restart: unless-stopped 라 Docker가 켜지면 다시 뜬다. 그런데 Docker Desktop 설정의
#   "로그인할 때 시작"이 꺼져 있으면 재부팅 뒤 DB·색인·Kafka가 모두 꺼진 채로 남는다.
#   Docker Desktop은 하나만 켜지므로 Docker 자체 설정과 함께 켜져 있어도 괜찮다. 관리자 권한은 필요 없다.
#
#   등록:  pwsh -ExecutionPolicy Bypass -File infra\register_docker_autostart.ps1
#   해제:  Unregister-ScheduledTask -TaskName "PartyPick docker-desktop" -Confirm:$false

$ErrorActionPreference = "Stop"
$exe = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
if (-not (Test-Path $exe)) { throw "Docker Desktop이 없다: $exe" }

$name = "PartyPick docker-desktop"
$action = New-ScheduledTaskAction -Execute $exe
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Description "파티픽: 로그인할 때 Docker Desktop 켜기 (컨테이너가 다시 뜨게)" -Force | Out-Null
Get-ScheduledTask -TaskName $name | Select-Object TaskName, State
