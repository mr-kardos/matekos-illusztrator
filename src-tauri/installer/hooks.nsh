; Remove the private Python environment when the user ticks "delete app data" in the
; uninstaller. The user's documents are kept. Keep the folder name in sync with
; ENV_DIR_NAME in src-tauri/src/paths.rs.
!macro NSIS_HOOK_POSTUNINSTALL
  ${If} $DeleteAppDataCheckboxState = 1
    RMDir /r "$LOCALAPPDATA\MatekosIllusztrator"
    ReadEnvStr $0 "ProgramData"
    RMDir /r "$0\MatekosIllusztrator"
  ${EndIf}
!macroend
