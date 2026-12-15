@echo off
rem Undo everything if the app was closed badly: proxy, tunnel, DNS.
taskkill /f /im tun2socks.exe >nul 2>nul
netsh advfirewall firewall delete rule name=WindroidaDNS-QUIC >nul 2>nul
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v ProxyEnable /t REG_DWORD /d 0 /f >nul
if exist "%~dp0dns_backup.json" (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-Command','$b=Get-Content ''%~dp0dns_backup.json'' | ConvertFrom-Json; foreach($r in $b){ if($r.dhcp){Set-DnsClientServerAddress -InterfaceIndex $r.index -ResetServerAddresses}else{Set-DnsClientServerAddress -InterfaceIndex $r.index -ServerAddresses $r.servers} }; Remove-Item ''%~dp0dns_backup.json''; ipconfig /flushdns'"
)
echo windroida dns: Done. Proxy off, tunnel stopped, DNS restored.
pause
