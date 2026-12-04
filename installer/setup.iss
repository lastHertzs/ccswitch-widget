; CC Switch 用量挂件 —— Inno Setup 安装脚本
;
; 设计要点：
;   1. PrivilegesRequired=lowest —— 装到 %LOCALAPPDATA%，不需要管理员权限。
;      挂件是个人小工具，弹 UAC 会让很多人直接放弃。
;   2. 固定 AppId —— 升级安装靠它识别成同一个软件，而不是又装一份。
;   3. 卸载时保留 %APPDATA%\ccswitch-widget —— 用户的窗口位置、汇率设置
;      不该因为重装就没了。要彻底清干净会单独问。
;   4. CloseApplications=yes —— 升级时自动关闭正在运行的挂件，
;      否则 exe 被占用导致覆盖失败。
;   5. 分发物是目录而非单文件（v0.2.7 起）。app 目录里 CCSwitchWidget.exe
;      旁边有一个 _internal\ 子目录，里面是解释器与全部依赖。单文件版每次
;      启动都要自解压到 %TEMP%，慢且在解压中断时报「找不到 python3XX.dll」。
;      千万不要把 [Files] 改回只拷 exe —— 那样装出来的程序双击必然弹缺 DLL。

#define AppName "CC Switch 用量挂件"
#define AppShortName "CCSwitchWidget"
#define AppPublisher "lastHertzs"
#define AppURL "https://github.com/lastHertzs/ccswitch-widget"

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{8F3A2C1E-7B4D-4E9A-9C5F-2D6B8E1A4C73}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={localappdata}\Programs\{#AppShortName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=CCSwitchWidget-{#AppVersion}-setup
SetupIconFile=..\tray.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppShortName}.exe
CloseApplications=yes
RestartApplications=no
; 升级时允许覆盖旧文件
AllowNoIcons=yes
DisableDirPage=auto
DisableReadyMemo=no

[Languages]
; 只用简体中文。Default.isl 随 Inno Setup 主程序附带，
; 英文包在外置的 Languages\ 目录里，默认安装不含，加了会编译失败。
Name: "chinesesimp"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"; Flags: unchecked
Name: "startupicon"; Description: "开机自动启动"; GroupDescription: "附加任务:"; Flags: unchecked

[Files]
; 递归拷整个 onedir 产物：CCSwitchWidget.exe + _internal\（解释器、tcl/tk、依赖 DLL）。
; recursesubdirs 与 createallsubdirs 缺一不可，否则 _internal 里的子目录会被漏掉，
; 装完就是一个「有 exe 但缺 DLL」的空壳。
Source: "..\dist\CCSwitchWidget\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppShortName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppShortName}.exe"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppShortName}.exe"; Tasks: startupicon

[Run]
Filename: "{app}\{#AppShortName}.exe"; Description: "立即运行 {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 卸载时只清安装目录的残留，不动 %APPDATA% 里的用户配置
Type: filesandordirs; Name: "{app}"

[Code]
// 升级安装时，若旧版本正在运行，CloseApplications 会尝试关闭；
// 这里额外等待进程退出，避免文件占用导致覆盖失败。
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec('taskkill.exe', '/IM {#AppShortName}.exe /F', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  Sleep(600);
  Result := '';
end;
