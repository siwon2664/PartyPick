# Docker (WSL) 안의 파일 캐시를 30분마다 비워 Windows에 메모리를 돌려준다 (12/20, 16GB 노트북).
# 컨테이너가 실제로 쓰는 메모리는 건드리지 않고 다시 읽을 수 있는 캐시만 비운다. 첫 검색이 조금 느려질 수 있다.
# .wslconfig의 autoMemoryReclaim=dropcache는 WSL이 놀 때만 비우는데, Flink·Elasticsearch가 늘 돌아서 잘 안 논다.
#
#   pwsh -ExecutionPolicy Bypass -File infra\register_wsl_cache_drop.ps1
$name = "PartyPick wsl-cache-drop"
# conhost --headless: 30분마다 검은 창이 뜨지 않게
$action = New-ScheduledTaskAction -Execute "conhost.exe" `
    -Argument '--headless wsl.exe -d docker-desktop sh -c "sync; echo 1 > /proc/sys/vm/drop_caches"'
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 30)).Repetition
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Description "파티픽: Docker(WSL) 파일 캐시를 30분마다 비워 Windows 메모리 확보" -Force | Out-Null
Start-ScheduledTask -TaskName $name
Get-ScheduledTask -TaskName $name | Select-Object TaskName, State
