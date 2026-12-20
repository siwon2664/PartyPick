# 발표 (12/24)까지 Windows 업데이트가 컴퓨터를 마음대로 다시 켜지 않게 한다 (12/20).
# 12/20 07:14에 업데이트 재부팅으로 로그인 전까지 수집이 8시간 넘게 멈췄다 (수집기는 로그인해야 켜짐).
#
#   - 업데이트를 12/27 09:00 KST까지 일시 중지 (설정 앱의 "업데이트 일시 중지"와 같은 값). 그 뒤에는 다시 받는다
#   - 사용 시간을 06~24시로 (Windows가 허용하는 최대 18시간). 이 시간에는 업데이트 재부팅을 하지 않는다
#
# 관리자 권한이 필요하다:  Start-Process pwsh -Verb RunAs -ArgumentList '-File', 'infra\pause_windows_update.ps1'
# 되돌리기: 설정 → Windows 업데이트 → "업데이트 다시 시작"
$until = "2026-12-27T00:00:00Z"
$now = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$k = "HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings"
New-Item $k -Force | Out-Null
$vals = @{
    PauseUpdatesStartTime = $now;          PauseUpdatesExpiryTime = $until
    PauseQualityUpdatesStartTime = $now;   PauseQualityUpdatesEndTime = $until
    PauseFeatureUpdatesStartTime = $now;   PauseFeatureUpdatesEndTime = $until
}
foreach ($n in $vals.Keys) { Set-ItemProperty $k -Name $n -Value $vals[$n] -Type String }
Set-ItemProperty $k -Name ActiveHoursStart -Value 6 -Type DWord
Set-ItemProperty $k -Name ActiveHoursEnd -Value 0 -Type DWord
Set-ItemProperty $k -Name SmartActiveHoursState -Value 0 -Type DWord   # 사용 패턴으로 바꾸지 않게
Get-ItemProperty $k | Select-Object PauseUpdatesExpiryTime, ActiveHoursStart, ActiveHoursEnd | Format-List
