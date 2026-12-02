[Setup]
AppName=AI Szinkron Fordito
AppVersion=0.2.0
DefaultDirName=D:\Ai_szinkron
DefaultGroupName=AI Szinkron Fordito
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=AI_Szinkron_Fordito_v0.2.0_Setup
Compression=lzma2
SolidCompression=yes
[Files]
Source: "profiles.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "app.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "start.bat"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{group}\AI Szinkron Fordito"; Filename: "{app}\start.bat"; WorkingDir: "{app}"
Name: "{userdesktop}\AI Szinkron Fordito"; Filename: "{app}\start.bat"; WorkingDir: "{app}"
