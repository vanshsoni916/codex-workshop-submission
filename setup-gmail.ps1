$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
[Windows.Forms.Application]::EnableVisualStyles()
Set-Location -LiteralPath $PSScriptRoot
$dir=Join-Path $env:LOCALAPPDATA 'SaaSRadar'
$recipient=(Get-Content (Join-Path $dir 'recipient.txt') -Raw).Trim()
$f=New-Object Windows.Forms.Form
$f.Text='SaaS Radar | Gmail setup'
$f.Width=560
$f.Height=365
$f.StartPosition='CenterScreen'
$f.TopMost=$true
function Add-RadarField($kind,$caption,$y){
 $widget=New-Object "Windows.Forms.$kind"
 $widget.SetBounds(20,$y,500,30)
 $widget.Text=$caption
 $f.Controls.Add($widget)
 return $widget
}
$heading=Add-RadarField Label "Send top five to $recipient from this Gmail address:" 15
$address=Add-RadarField TextBox '' 47
$label=Add-RadarField Label 'Gmail app password (16 characters, not your account password)' 82
$pw=Add-RadarField TextBox '' 112
$pw.UseSystemPasswordChar=$true
$link=Add-RadarField LinkLabel 'Create a Google app password for the sending account' 148
$link.Add_LinkClicked({Start-Process 'https://myaccount.google.com/apppasswords'})
$button=Add-RadarField Button 'Verify Gmail, save and enable delivery' 185
$msg=Add-RadarField Label 'Your credential will be encrypted for this Windows user.' 232
$msg.Height=70
$button.Add_Click({
 try {
 $button.Enabled=$false
 $senderAddress=$address.Text.Trim()
 $secretValue=$pw.Text -replace '\s',''
 if ($senderAddress -notmatch '^[^@\s]+@gmail\.com$' -or $secretValue.Length -ne 16) {$msg.Text='Enter the sending Gmail address and its 16-character app password.';return}
 $msg.Text='Checking Gmail sign-in...'
 $f.Refresh()
 $env:RADAR_MAIL_SENDER=$senderAddress
 $env:RADAR_MAIL_SECRET=$secretValue
 & .\.venv\Scripts\python.exe -c "import os,smtplib,ssl; s=smtplib.SMTP_SSL('smtp.gmail.com',465,timeout=18,context=ssl.create_default_context());s.login(os.environ['RADAR_MAIL_SENDER'],os.environ['RADAR_MAIL_SECRET']);s.quit()"
 if ($LASTEXITCODE -ne 0) {$msg.Text='Gmail sign-in failed. Check your network, sender and app password. Use a Google app password, not your normal password.';return}
 $sec=ConvertTo-SecureString $secretValue -AsPlainText -Force
 @{Sender=$senderAddress;Recipient=$recipient;Provider='gmail';Server='smtp.gmail.com';Secret=$sec} | Export-Clixml -LiteralPath (Join-Path $dir 'mail.xml')
 $f.Close()
 } catch {$msg.Text='Setup error: '+$_.Exception.GetType().Name}
 finally {$env:RADAR_MAIL_SECRET=$null;$button.Enabled=$true}
})
$f.AcceptButton=$button
[void]$f.ShowDialog()
$f.Dispose()