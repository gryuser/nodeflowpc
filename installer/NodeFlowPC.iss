; NodeFlowPC Windows Installer Script (Inno Setup 6)
#define MyAppName "NodeFlowPC"
#define MyAppVersion "2.0.1"
#define MyAppPublisher "NodeFlowPC"
#define MyAppURL "https://github.com/gryuser/nodeflowpc"
#define MyAppExeName "NodeFlowPC.exe"

[Setup]
AppId={{8E2C6D9A-4B73-4F2A-9D1C-5E7A3C8B2F10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
PrivilegesRequired=lowest
OutputDir=..\build_release\installer
OutputBaseFilename=NodeFlowPC-{#MyAppVersion}-win64-Setup
SetupIconFile=..\ui\nodeflow.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\NodeFlowPC\*"; DestDir: "{app}"; Excludes: "data\*,runtime\*"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  AppDir: String;
  PsCmd: String;
  I: Integer;
begin
  Result := '';
  AppDir := ExpandConstant('{app}');
  { Gracefully terminate NodeFlowPC and its child xray/sing-box processes }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM NodeFlowPC.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  { Also terminate any orphaned xray.exe / sing-box.exe running from this install directory }
  PsCmd := '-NoProfile -WindowStyle Hidden -Command "' +
    '$dir = ''' + AppDir + '''; ' +
    'Get-Process -Name xray,sing-box -ErrorAction SilentlyContinue | ' +
    'Where-Object { $_.Path -and $_.Path.StartsWith($dir, [StringComparison]::OrdinalIgnoreCase) } | ' +
    'Stop-Process -Force -ErrorAction SilentlyContinue"';
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), PsCmd, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  { Give Windows a brief moment to release file handles }
  for I := 1 to 6 do
  begin
    Sleep(250);
  end;
end;
