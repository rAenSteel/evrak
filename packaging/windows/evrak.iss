; Inno Setup script for Evrak All-in-One Windows x64 Installer
#define AppName "Evrak"
#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif
#define AppExeName "Evrak.exe"

[Setup]
AppId={{8C3E9B2D-7F1A-4E9B-B62E-EVRAK0000001}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Evrak Project
AppPublisherURL=https://github.com/rAenSteel/evrak
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\{#AppExeName}
#if FileExists("evrak.ico")
SetupIconFile=evrak.ico
#endif
Compression=lzma2/normal
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist
OutputBaseFilename=Evrak-Setup-{#AppVersion}-x64
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "contextmenu"; Description: "Windows Explorer right-click menu (Open with Evrak)"; GroupDescription: "Integration"

[Files]
Source: "..\..\dist\Evrak\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Classes\*\shell\Evrak"; ValueType: string; ValueData: "Open with Evrak"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\*\shell\Evrak"; ValueType: string; ValueName: "Icon"; ValueData: """{app}\{#AppExeName}"""; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\*\shell\Evrak\command"; ValueType: string; ValueData: """{app}\{#AppExeName}"" ""%1"""; Tasks: contextmenu

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
