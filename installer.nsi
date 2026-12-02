Unicode true
Name "Paste Dock"
OutFile "dist/PasteDock-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Paste Dock"
RequestExecutionLevel user
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File "dist/windows/PasteDock/PasteDock.exe"
  SetOutPath "$INSTDIR\_internal"
  File /r "dist/windows/PasteDock/_internal/*"
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\Paste Dock"
  CreateShortcut "$SMPROGRAMS\Paste Dock\Paste Dock.lnk" "$INSTDIR\PasteDock.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PasteDock" "DisplayName" "Paste Dock"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PasteDock" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PasteDock" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PasteDock" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$SMPROGRAMS\Paste Dock\Paste Dock.lnk"
  RMDir "$SMPROGRAMS\Paste Dock"
  Delete "$INSTDIR\PasteDock.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR\_internal"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PasteDock"
SectionEnd
