; Inno Setup script: turns dist\ITPostsForYou\ into ITPostsForYou-Setup-<version>.exe.
;   iscc /DVersion=0.20.0 packaging\installer.iss          (packaging\build.ps1 does this)
;
; Per-user install: no admin rights, no UAC prompt; goes to %LOCALAPPDATA%\Programs\IT Posts For You.
; The user's data (%LOCALAPPDATA%\ITPostsForYou) is never touched by an update, and is removed by the
; uninstaller only when the user says so (or /DeleteData=yes in a silent uninstall).

#ifndef Version
  #error Pass the version: iscc /DVersion=x.y.z installer.iss
#endif
#define AppName "IT Posts For You"
#define ExeName "ITPostsForYou.exe"
#define DataDir "{localappdata}\ITPostsForYou"
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"

[Setup]
; AppId identifies the app across versions: never change it
AppId={{6F3C2A51-8E47-4B1D-9C55-2D7A1E0B9F42}
AppName={#AppName}
AppVersion={#Version}
AppVerName={#AppName} {#Version}
AppPublisher={#AppName}
AppPublisherURL=https://github.com/ahyz49/It-Posts-For-You
AppSupportURL=https://github.com/ahyz49/It-Posts-For-You
AppUpdatesURL=https://github.com/ahyz49/It-Posts-For-You/releases
VersionInfoVersion={#Version}
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName={#AppName}
UsePreviousTasks=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
SetupIconFile=..\src\itposts\app\assets\icon.ico
UninstallDisplayIcon={app}\{#ExeName}
UninstallDisplayName={#AppName}
OutputDir=..\dist
OutputBaseFilename=ITPostsForYou-Setup-{#Version}
Compression=lzma2/max
SolidCompression=yes
CloseApplications=no
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "startup"; Description: "Start {#AppName} when I sign in to Windows (recommended: posts only go out while it runs)"; Check: IsFreshInstall
Name: "desktopicon"; Description: "Put a shortcut on the desktop"; Flags: unchecked

[Files]
Source: "..\dist\ITPostsForYou\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; an update replaces the whole program folder, so files an older version had don't linger
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#ExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}"; Description: "Open {#AppName} now"; Flags: nowait postinstall skipifsilent

[Code]
var
  FreshInstall: Boolean;
  DeleteData: Boolean;

function ExePath(): String;
begin
  Result := ExpandConstant('{app}\{#ExeName}');
end;

function IsFreshInstall(): Boolean;
begin
  Result := FreshInstall;
end;

function InitializeSetup(): Boolean;
var
  Previous: String;
begin
  { an update keeps the user's own "Start with Windows" choice, made in the app's Settings }
  FreshInstall := not RegQueryStringValue(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6F3C2A51-8E47-4B1D-9C55-2D7A1E0B9F42}_is1',
    'InstallLocation', Previous);
  Result := True;
end;

{ Close a running copy (it finishes a post in progress first) before its files are replaced. }
procedure QuitRunningApp();
var
  Code: Integer;
begin
  if FileExists(ExePath()) then
    Exec(ExePath(), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  QuitRunningApp();
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
  Choice: String;
begin
  if (CurStep = ssPostInstall) and FreshInstall then begin
    if WizardIsTaskSelected('startup') then Choice := 'on' else Choice := 'off';
    Exec(ExePath(), '--start-with-windows ' + Choice, '', SW_HIDE, ewWaitUntilTerminated, Code);
  end;
end;

function InitializeUninstall(): Boolean;
begin
  QuitRunningApp();
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
begin
  if CurUninstallStep = usUninstall then begin
    if UninstallSilent() then
      DeleteData := CompareText(ExpandConstant('{param:DeleteData|no}'), 'yes') = 0
    else
      DeleteData := MsgBox('Also delete your content, posting times, settings and the saved Facebook '
        + 'connection?' + #13#10#13#10 + 'Choose No to keep them, for example if you will install '
        + '{#AppName} again. What was posted stays on Facebook either way.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
    if DeleteData then
      { the saved Facebook connection lives in Credential Manager: the app knows its entries }
      Exec(ExePath(), '--forget-secrets', '', SW_HIDE, ewWaitUntilTerminated, Code);
    RegDeleteValue(HKCU, '{#RunKey}', '{#AppName}');
  end;
  if (CurUninstallStep = usPostUninstall) and DeleteData then
    DelTree(ExpandConstant('{#DataDir}'), True, True, True);
end;
