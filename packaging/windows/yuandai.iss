; 远黛的 Windows 安装包（Inno Setup 6.5 以上）。packaging/windows/build.ps1 准备好文件后调用：
;   ISCC /DMyVersion=2026.1209.0930 /DSourceDir=...\build\win\stage /DArtDir=...\build\win\art /DOutDir=...\dist yuandai.iss
;
; 装好以后的样子（%LOCALAPPDATA%\Programs\YuanDai，不要管理员权限）：
;   远黛.exe     带她图标的程序：桌面、开始菜单、任务栏、开机自动启动都指向它（packaging/windows/launcher）
;   app\         程序文件、自带的 Python、卸载程序——平时不用打开
; 她的东西（设置、记忆、聊天、API Key）在 %LOCALAPPDATA%\YuanDai\data，不在这里：安装、更新、卸载都碰不到。
;
; - 远黛里点“更新”：下载新版安装包，远黛退出后启动器（launch.py run_pending_update）悄悄运行它
;   （/VERYSILENT），装完下面 [Run] 那一行再把远黛打开。
; - 自己下载安装包重装 / 卸载时远黛还开着：先请她正常退出（QuitRunning），不硬关。
; - 没有代码签名：第一次运行 Windows 会提示“未知发布者”，点“更多信息 → 仍要运行”。

#ifndef MyVersion
  #define MyVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\build\win\stage"
#endif
#ifndef ArtDir
  #define ArtDir "..\..\build\win\art"
#endif
#ifndef OutDir
  #define OutDir "..\..\dist"
#endif

[Setup]
AppId={{811E882C-C741-49D1-93DC-525D4A13D22A}
AppName=远黛
AppVerName=远黛 {#MyVersion}
AppVersion={#MyVersion}
AppPublisher=Alaxee
AppPublisherURL=https://github.com/alaxeecc/yuandai-releases
AppSupportURL=https://github.com/alaxeecc/yuandai-releases
AppUpdatesURL=https://github.com/alaxeecc/yuandai-releases/releases
AppCopyright=© 2026 Alaxee
VersionInfoVersion={#MyVersion}.0
VersionInfoProductName=远黛
VersionInfoDescription=远黛 安装程序
VersionInfoCompany=Alaxee
DefaultDirName={localappdata}\Programs\YuanDai
DefaultGroupName=远黛
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
DisableWelcomePage=no
UsePreviousAppDir=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutDir}
OutputBaseFilename=YuanDai-Setup-{#MyVersion}
SetupIconFile={#SourceDir}\app\yuandai\webui\icons\app.ico
UninstallDisplayIcon={app}\远黛.exe
UninstallDisplayName=远黛
UninstallFilesDir={app}\app
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardImageFile={#ArtDir}\wizard-large-100.bmp,{#ArtDir}\wizard-large-200.bmp
WizardSmallImageFile={#ArtDir}\wizard-small-100.bmp,{#ArtDir}\wizard-small-200.bmp
WizardImageAlphaFormat=premultiplied
ShowLanguageDialog=no
CloseApplications=yes
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no

[Languages]
Name: "zh"; MessagesFile: "ChineseSimplified.isl"

[LangOptions]
DialogFontName=Microsoft YaHei UI
DialogFontSize=9
WelcomeFontName=Microsoft YaHei UI
WelcomeFontSize=14

[Messages]
WelcomeLabel1=欢迎来到远黛
WelcomeLabel2=远黛是住在你电脑里的她：陪你说话，帮你做事，也会自己慢慢长大。%n%n安装只要一分钟，不需要管理员权限。她的记忆、聊天和设置单独放着，以后更新、重装都不会丢。
FinishedHeadingLabel=装好了
FinishedLabelNoIcons=远黛已经装好。在“开始”菜单里搜“远黛”就能找到她。%n%n关掉窗口她不会走，会在屏幕右下角的托盘里接着陪你。
FinishedLabel=远黛已经装好，“开始”菜单里有她。%n%n关掉窗口她不会走，会在屏幕右下角的托盘里接着陪你。
ClickFinish=点“完成”关闭安装向导。
ConfirmUninstall=确定要卸载远黛吗？%n%n她的记忆、聊天和设置不会删除，以后重新安装会接着用。
UninstalledAll=远黛已经卸载。%n%n她的记忆和设置还留着，重新安装就能接着用。

[InstallDelete]
; 程序和自带的 Python 每次整个换新（旧版删掉的文件不留着）；她的东西不在这里
Type: filesandordirs; Name: "{app}\app\yuandai"
Type: filesandordirs; Name: "{app}\app\python"
Type: filesandordirs; Name: "{app}\app\skills"
Type: filesandordirs; Name: "{app}\app\evals"
Type: filesandordirs; Name: "{app}\app\money"
Type: filesandordirs; Name: "{app}\app\world"
Type: filesandordirs; Name: "{app}\app\stock"
Type: filesandordirs; Name: "{app}\app\tests"
Type: files; Name: "{app}\app\spawn-python"
; 2026.1202 以前的排法（文件全摊在安装文件夹里，只看得到一个卸载程序）：收进 app\ 以后把老的清掉
Type: filesandordirs; Name: "{app}\yuandai"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\skills"
Type: filesandordirs; Name: "{app}\evals"
Type: filesandordirs; Name: "{app}\money"
Type: filesandordirs; Name: "{app}\world"
Type: filesandordirs; Name: "{app}\stock"
Type: filesandordirs; Name: "{app}\tests"
Type: files; Name: "{app}\pytest.ini"
Type: files; Name: "{app}\config.yaml"
Type: files; Name: "{app}\launch.py"
Type: files; Name: "{app}\远黛.pyw"
Type: files; Name: "{app}\requirements*.txt"
Type: files; Name: "{app}\.env.example"
Type: files; Name: "{app}\README.md"
Type: files; Name: "{app}\installed.json"
Type: files; Name: "{app}\unins000.exe"
Type: files; Name: "{app}\unins000.dat"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
; AppUserModelID 和她的窗口（yuandai/native_window.py APP_ID）一样：任务栏上固定的图标、开着的窗口是同一个，点固定的图标也走 远黛.exe
Name: "{autoprograms}\远黛"; Filename: "{app}\远黛.exe"; WorkingDir: "{app}"; Comment: "打开远黛"; AppUserModelID: "Alaxee.YuanDai"
Name: "{autodesktop}\远黛"; Filename: "{app}\远黛.exe"; WorkingDir: "{app}"; Comment: "打开远黛"; AppUserModelID: "Alaxee.YuanDai"; Check: WantDesktopIcon

[UninstallDelete]
; 运行时生成的文件（__pycache__、设置里后来装的组件）也一起删；她的东西不在这里
Type: filesandordirs; Name: "{app}\app"

[Run]
; 桌面图标换过（远山）：让 Windows 重读图标缓存，桌面快捷方式、任务栏固定的图标马上换，不用等重启
Filename: "{sys}\ie4uinit.exe"; Parameters: "-show"; Flags: runhidden skipifdoesntexist
; 手动安装：最后一页勾着“现在打开远黛”；远黛里点“更新”（悄悄安装）：装完自动打开
Filename: "{app}\远黛.exe"; WorkingDir: "{app}"; Description: "现在打开远黛"; Flags: postinstall nowait

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{811E882C-C741-49D1-93DC-525D4A13D22A}_is1';

var
  Upgrading: Boolean;

// 桌面图标：第一次安装放一个；更新时只换掉已有的（他删掉了就不再放回来）
function WantDesktopIcon(): Boolean;
begin
  Result := (not Upgrading) or FileExists(ExpandConstant('{autodesktop}\远黛.lnk'));
end;

// 远黛还开着：请她正常退出（和远黛自己替换旧版本时一样，/api/shutdown），最多等 25 秒
procedure QuitRunning();
var
  Script: String;
  Path: String;
  Code: Integer;
begin
  Path := AddBackslash(GetTempDir()) + 'yuandai-quit.ps1';
  Script :=
    '$f = Join-Path $env:LOCALAPPDATA "YuanDai\data\desktop\instance.json"' + #13#10 +
    'if (-not (Test-Path $f)) { exit 0 }' + #13#10 +
    'try { $i = Get-Content $f -Raw | ConvertFrom-Json } catch { exit 0 }' + #13#10 +
    '$p = Get-Process -Id $i.pid -ErrorAction SilentlyContinue' + #13#10 +
    'if (-not $p -or -not ($p.Path -like "*YuanDai*")) { exit 0 }' + #13#10 +
    'try { $r = [Net.WebRequest]::Create("http://127.0.0.1:$($i.port)/api/shutdown"); $r.Method = "POST"; $r.Proxy = $null; ' +
    '$r.Headers.Add("x-yuandai", "1"); $r.ContentLength = 0; $r.Timeout = 5000; $r.GetResponse().Close() } catch { }' + #13#10 +
    '[void]$p.WaitForExit(25000)' + #13#10 +
    'Start-Sleep -Milliseconds 1500' + #13#10;
  if SaveStringToFile(Path, Script, False) then
  begin
    Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + Path + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
    DeleteFile(Path);
  end;
end;

function InitializeSetup(): Boolean;
begin
  Upgrading := RegKeyExists(HKEY_CURRENT_USER, UninstallKey);
  // 远黛里点“更新”时，远黛刚刚退出：等几秒让它的进程放开程序文件
  if WizardSilent() then
    Sleep(4000);
  Result := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  QuitRunning();
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Old: String;
begin
  // 开着“开机自动启动”的：改成指向 远黛.exe（老版本写的是 python\pythonw.exe，那个文件已经挪走了）
  if (CurStep = ssPostInstall) and RegQueryStringValue(HKEY_CURRENT_USER, RunKey, 'YuanDai', Old) then
    RegWriteStringValue(HKEY_CURRENT_USER, RunKey, 'YuanDai', '"' + ExpandConstant('{app}\远黛.exe') + '" --quiet');
end;

function InitializeUninstall(): Boolean;
begin
  QuitRunning();
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  // 卸载时顺手关掉“开机自动启动”（yuandai/desktop.py 写的 HKCU\...\Run\YuanDai）；她的东西不删
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, RunKey, 'YuanDai');
end;
