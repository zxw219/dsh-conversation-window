# Optional per-user check. Running this script with no arguments is read-only.
[CmdletBinding(SupportsShouldProcess)]
param([ValidateSet('Status', 'Enable', 'Disable')][string]$Action = 'Status')
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = 'DSH Conversation Window - ' + $identity.User.Value
$description = 'Check the DSH conversation window adapter every five minutes. Applies verified updates only when DSH is closed.'
$task = Get-ScheduledTask -TaskPath '\' | Where-Object { $_.TaskName -eq $name }
if ($task -and $task.Description -ne $description) {
    throw 'Task name already in use. Refusing to change an unrelated task.'
}
if ($Action -eq 'Status') {
    if ($task) { $task | Select-Object TaskName, State, Description, Actions }
    else { Write-Output 'Automatic checks are off.' }
    return
}
if ($Action -eq 'Disable') {
    if ($task -and $PSCmdlet.ShouldProcess($name, 'Unregister this update check')) {
        Unregister-ScheduledTask -TaskName $name -TaskPath '\' -Confirm:$false
    }
    return
}
if ($task) { throw 'Already registered. Disable first to change the source location.' }
$python = (& python -I -B -c "import sys; assert sys.version_info >= (3,10); print(sys.executable)")
if ($LASTEXITCODE -ne 0 -or !$python) { throw 'Python 3.10+ is required.' }
$pythonw = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
$script = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'auto_adapter.py')).Path
if (!(Test-Path -LiteralPath $pythonw -PathType Leaf)) { throw 'pythonw.exe not found.' }
$run = New-ScheduledTaskAction -Execute $pythonw -Argument ('-I -B -X utf8 "' + $script + '" poll')
$repeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$user = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
if ($PSCmdlet.ShouldProcess($name, 'Register an interactive-user check every five minutes')) {
    Register-ScheduledTask -TaskName $name -TaskPath '\' -Description $description -Action $run -Trigger $repeat -Principal $user -Settings $settings
}
