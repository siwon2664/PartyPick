# Docker (WSL) 안의 파일 캐시를 30분마다 비워 Windows에 메모리를 돌려준다 (12/20, 16GB 노트북).
# 컨테이너가 실제로 쓰는 메모리는 건드리지 않고 다시 읽을 수 있는 캐시만 비운다. 첫 검색이 조금 느려질 수 있다.
# .wslconfig의 autoMemoryReclaim=dropcache는 WSL이 놀 때만 비우는데, Flink·Elasticsearch가 늘 돌아서 잘 안 논다.
#
#   pwsh -ExecutionPolicy Bypass -File infra\register_wsl_cache_drop.ps1
$name = "PartyPick wsl-cache-drop"
# conhost --headless: 30분마다 검은 창이 뜨지 않게
$action = New-ScheduledTaskAction -Execute "conhost.exe" `
    -Argument '--headless wsl.exe -d docker-desktop sh -c "sync; echo 1 > /proc/sys/vm/drop_caches"'
# 로그인할 때부터 30분마다 + 지금 등록한 때부터 30분마다 (로그인 트리거만 두면 다음 로그인 전까지 반복이 안 시작됨)
$every = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 30)).Repetition
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$logon.Repetition = $every
$now = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 30)
$trigger = @($logon, $now)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Description "파티픽: Docker(WSL) 파일 캐시를 30분마다 비워 Windows 메모리 확보" -Force | Out-Null
Start-ScheduledTask -TaskName $name
Get-ScheduledTask -TaskName $name | Select-Object TaskName, State
