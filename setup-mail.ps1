$ErrorActionPreference = 'Stop'
$provider = Read-Host 'Provider (Enter for Gmail, or type resend)'
if (!$provider) {$provider="gmail"}
if ($provider -notin @('gmail','resend')) {throw 'Unsupported provider'}
$sender = (Read-Host 'Sender email address').Trim()
$recipient = (Get-Content -LiteralPath (Join-Path $env:LOCALAPPDATA 'SaaSRadar\recipient.txt') -Raw).Trim()
foreach ($address in @($sender,$recipient)) {
    if ([Net.Mail.MailAddress]::new($address).Address -ne $address) {throw 'Enter a plain email address'}
}
$secret = Read-Host 'Gmail app password or Resend API key' -AsSecureString
if (!$secret.Length) {throw 'Empty credential'}
$cfg = Join-Path $env:LOCALAPPDATA 'SaaSRadar\mail.xml'
@{Sender=$sender;Recipient=$recipient;Provider=$provider.ToLower();Server='smtp.gmail.com';Secret=$secret} | Export-Clixml -LiteralPath $cfg
Write-Output 'Saved for this Windows user. The next scheduled run will use these settings.'
