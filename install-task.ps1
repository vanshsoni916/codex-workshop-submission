$ErrorActionPreference='Stop'
$name='SaaS Radar - Two Hour Digest'
$root=$PSScriptRoot
$action=New-ScheduledTaskAction -Execute "$PSHOME\powershell.exe" -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File "' + $root + '\run-radar.ps1"') -WorkingDirectory $root
$triggers=foreach ($hour in (0..11)) {New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours(2*$hour))}
$options=New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 100)
$principal=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $triggers -Settings $options -Principal $principal -Description 'Collect and rank SaaS news every two hours. Send only when configured.' -ErrorAction Stop
Start-ScheduledTask -TaskName $name
Get-ScheduledTaskInfo -TaskName $name