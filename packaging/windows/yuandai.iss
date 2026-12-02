; 远黛的 Windows 安装包（Inno Setup 6）。packaging/windows/build.ps1 准备好文件后调用：
;   ISCC /DMyVersion=2026.1209.0930 /DSourceDir=...\build\win\app /DOutDir=...\dist [/DZhIsl=ChineseSimplified.isl] yuandai.iss
;
; - 装到 %LOCALAPPDATA%\Programs\YuanDai，不要管理员权限；桌面和“开始”菜单各一个“远黛”。
; - 她的东西（设置、记忆、聊天、API Key）在 %LOCALAPPDATA%\YuanDai\data，不在这里：安装、更新、卸载都碰不到。
; - 远黛里点“更新”：下载新版安装包，远黛退出后启动器（launch.py run_pending_update）悄悄运行它
;   （/VERYSILENT），装完下面 [Run] 那一行再把远黛打开。
; - 没有代码签名：第一次运行 Windows 会提示“未知发布者”，点“更多信息 → 仍要运行”。

#ifndef MyVersion
  #define MyVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\build\win\app"
#endif
#ifndef OutDir
  #define OutDir "..\..\dist"
#endif

[Setup]
AppId={{811E882C-C741-49D1-93DC-525D4A13D22A}
AppName=远黛
AppVerName=远黛 {#MyVersion}
AppVersion={#MyVersion}
AppPublisher=alaxeecc
DefaultDirName={localappdata}\Programs\YuanDai
DefaultGroupName=远黛
DisableProgramGroupPage=yes
DisableDirPage=auto
UsePreviousAppDir=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutDir}
OutputBaseFilename=YuanDai-Setup-{#MyVersion}
SetupIconFile={#SourceDir}\yuandai\webui\icons\icon-day.ico
UninstallDisplayIcon={app}\yuandai\webui\icons\icon-day.ico
UninstallDisplayName=远黛
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
#ifdef ZhIsl
Name: "zh"; MessagesFile: "{#ZhIsl}"
#else
Name: "en"; MessagesFile: "compiler:Default.isl"
#endif

[InstallDelete]
; 程序和自带的 Python 每次整个换新（旧版删掉的文件不留着）；她的东西不在这里
Type: filesandordirs; Name: "{app}\yuandai"
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autodesktop}\远黛"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\远黛.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\yuandai\webui\icons\icon-day.ico"
Name: "{autoprograms}\远黛"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\远黛.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\yuandai\webui\icons\icon-day.ico"

[Run]
; 手动安装：最后一页勾着“打开远黛”；远黛里点“更新”（悄悄安装）：装完自动打开
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\远黛.pyw"""; WorkingDir: "{app}"; Description: "打开远黛"; Flags: postinstall nowait

[Code]
function InitializeSetup(): Boolean;
begin
  // 远黛里点“更新”时，远黛刚刚退出：等几秒让它的进程放开程序文件
  if WizardSilent() then
    Sleep(4000);
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  // 卸载时顺手关掉“开机自动启动”（yuandai/desktop.py 写的 HKCU\...\Run\YuanDai）；她的东西不删
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'YuanDai');
end;
