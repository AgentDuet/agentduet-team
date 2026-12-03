#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{8A62A9D5-0B19-4BB7-A59B-145C08BE28A3}
AppName=AgentDuet Team
AppVersion={#AppVersion}
AppPublisher=B3 Networks
DefaultDirName={localappdata}\Programs\AgentDuet Team
DefaultGroupName=AgentDuet Team
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=..\..\dist-bin
OutputBaseFilename=agentduet-team-windows-x64
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
UninstallDisplayName=AgentDuet Team
WizardStyle=modern
LicenseFile=..\..\LICENSE

[Files]
Source: "..\..\dist-bin\winui\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\..\dist-bin\agentduet-desktop\*"; DestDir: "{app}\daemon"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\NOTICE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\dist-bin\THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\AgentDuet Team"; Filename: "{app}\AgentDuetTeam.exe"
Name: "{autodesktop}\AgentDuet Team"; Filename: "{app}\AgentDuetTeam.exe"; Tasks: desktopicon

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\AgentDuetTeam.exe"; Description: "Launch AgentDuet Team"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\daemon\agentduet-desktop.exe"; Parameters: "stop"; Flags: runhidden

[UninstallDelete]
; Only Team's explicit Start at Login registration. Preserve recordings and credentials.
Type: files; Name: "{userappdata}\Microsoft\Windows\Start Menu\Programs\Startup\agentduet-team.cmd"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Daemon: String;
begin
  Result := '';
  Daemon := ExpandConstant('{app}\daemon\agentduet-desktop.exe');
  if FileExists(Daemon) then
    Exec(Daemon, 'stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM AgentDuetTeam.exe', '',
    SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
begin
  if CurUninstallStep = usUninstall then
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM AgentDuetTeam.exe', '',
      SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;
