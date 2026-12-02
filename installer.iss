[Setup]
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\AI_Szinkron_Fordito.exe
AppName=AI Szinkron Fordito
AppVersion=0.6.1
DefaultDirName=D:\Ai_szinkron_program
DisableDirPage=no
UsePreviousAppDir=yes
DefaultGroupName=AI Szinkron Fordito
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=AI_Szinkron_Fordito_v0.6.1_Setup
Compression=lzma2
SolidCompression=yes
[Files]
Source: "audio_mix.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "timing.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "assets\app.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "voice_library.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist-launcher\AI_Szinkron_Fordito.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "Runtime\*"; DestDir: "{app}\Runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "ffmpeg\*"; DestDir: "{app}\ffmpeg"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "profiles.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "app.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "start.bat"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{group}\AI Szinkron Fordito"; Filename: "{app}\AI_Szinkron_Fordito.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\AI Szinkron Fordito"; Filename: "{app}\AI_Szinkron_Fordito.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\AI_Szinkron_Fordito.exe"; Description: "AI Szinkron Fordito inditasa"; Flags: nowait postinstall skipifsilent
