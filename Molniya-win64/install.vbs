Option Explicit

Dim shell, fso, folder, powershell, command, argument, index, result
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
powershell = shell.ExpandEnvironmentStrings("%SystemRoot%") & "\System32\WindowsPowerShell\v1.0\powershell.exe"
command = """" & powershell & """ -NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & folder & "\install.ps1"" -Quiet"

For index = 0 To WScript.Arguments.Count - 1
    argument = LCase(WScript.Arguments(index))
    If argument = "-uninstall" Then
        command = command & " -Uninstall"
    ElseIf argument = "-download-ffmpeg" Then
        command = command & " -DownloadFFmpeg"
    Else
        MsgBox "Unknown option: " & WScript.Arguments(index), 16, "Molniya"
        WScript.Quit 1
    End If
Next

result = shell.Run(command, 0, True)
If result <> 0 Then
    MsgBox "Molniya setup failed. Run install.bat to see the error.", 16, "Molniya"
End If
WScript.Quit result
