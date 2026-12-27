$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$cfg = Join-Path $env:LOCALAPPDATA 'SaaSRadar\mail.xml'
if (Test-Path -LiteralPath $cfg) {
    $settings = Import-Clixml -LiteralPath $cfg
    $env:RADAR_MAIL_SENDER = $settings.Sender
    $env:RADAR_MAIL_RECIPIENT = $settings.Recipient
    $env:RADAR_MAIL_PROVIDER = $settings.Provider
    $env:RADAR_MAIL_HOST = $settings.Server
    $env:RADAR_MAIL_SECRET = [Net.NetworkCredential]::new('', $settings.Secret).Password
}
& .\.venv\Scripts\python.exe -X utf8 -m radar.job
exit $LASTEXITCODE