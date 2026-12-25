# ============================================================
#  Молния — установщик для Windows 10/11 (без прав администратора)
#
#  Скрытый запуск: двойной клик по install.vbs
#  Диагностика в CMD: install.bat
#  Удаление без CMD: wscript.exe install.vbs -uninstall
# ============================================================
param(
    [switch]$Uninstall,
    [switch]$Quiet,
    [switch]$DownloadFFmpeg
)

$ErrorActionPreference = "Stop"
$src  = $PSScriptRoot
$dest = "$env:LOCALAPPDATA\Molniya"

function Line { Write-Host ("-" * 58) -ForegroundColor DarkGray }

Write-Host ""
Write-Host "  Молния - мгновенный просмотр фото и видео" -ForegroundColor Cyan
Line

$exts = @(".jpg",".jpeg",".png",".gif",".webp",".bmp",".tif",".tiff",".ico",
          ".mp4",".mkv",".webm",".mov",".avi",".mpg",".mpeg",".ts",
          ".mp3",".flac",".wav",".ogg",".m4a",".aac",".opus")

# ---------------------------------------------------------------- удаление
if ($Uninstall) {
    Write-Host "Удаляю Молнию..." -ForegroundColor Cyan
    # ярлык
    $lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Молния (Molniya).lnk"
    if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "  ярлык удалён" }
    # ассоциации
    Remove-Item "HKCU:\Software\Classes\Molniya.Viewer" -Recurse -Force -ErrorAction SilentlyContinue
    foreach ($e in $exts) {
        $p = "HKCU:\Software\Classes\$e\OpenWithProgids"
        if (Test-Path $p) { Remove-ItemProperty -Path $p -Name "Molniya.Viewer" -ErrorAction SilentlyContinue }
    }
    Write-Host "  ассоциации сняты"
    # PATH
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($userPath -and $userPath.Contains($dest)) {
        $new = ($userPath.Split(";") | Where-Object { $_ -and $_ -ne $dest }) -join ";"
        [Environment]::SetEnvironmentVariable("Path", $new, "User")
        Write-Host "  PATH очищен"
    }
    # файлы
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force; Write-Host "  файлы удалены" }
    Line
    Write-Host "Готово. Молния удалена с этого компьютера." -ForegroundColor Green
    exit 0
}

# ---------------------------------------------------------------- установка
if (-not (Test-Path "$src\molniya.exe")) {
    Write-Host "Ошибка: рядом с install.bat нет molniya.exe!" -ForegroundColor Red
    exit 1
}

Write-Host "[1/4] Копирую файлы в $dest"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item "$src\molniya.exe"  "$dest\molniya.exe"  -Force
Copy-Item "$src\molniya.ico"  "$dest\molniya.ico"  -Force
Write-Host "      molniya.exe, molniya.ico -> OK" -ForegroundColor Green

Write-Host "[2/4] Добавляю в PATH (для запуска 'molniya' из терминала)"
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $userPath) { $userPath = "" }
if ($userPath -notlike "*$dest*") {
    [Environment]::SetEnvironmentVariable("Path", ($userPath.TrimEnd(";") + ";" + $dest), "User")
    Write-Host "      добавлено (новые терминалы подхватят)" -ForegroundColor Green
} else {
    Write-Host "      уже в PATH" -ForegroundColor DarkGray
}

Write-Host "[3/4] Ярлык в меню Пуск"
$lnkPath = Join-Path ([Environment]::GetFolderPath("Programs")) "Молния (Molniya).lnk"
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnkPath)
$sc.TargetPath    = "$dest\molniya.exe"
$sc.IconLocation  = "$dest\molniya.ico,0"
$sc.Description   = "Мгновенный просмотр фото и видео"
$sc.Save()
Write-Host "      $lnkPath" -ForegroundColor Green

Write-Host "[4/4] Регистрация 'Открыть с помощью -> Молния' (без админа)"
New-Item -Path "HKCU:\Software\Classes\Molniya.Viewer" -Force | Out-Null
Set-Item  -Path "HKCU:\Software\Classes\Molniya.Viewer" -Value "Молния — фото и видео"
New-Item -Path "HKCU:\Software\Classes\Molniya.Viewer\DefaultIcon" -Force | Out-Null
Set-Item  -Path "HKCU:\Software\Classes\Molniya.Viewer\DefaultIcon" -Value "$dest\molniya.ico"
New-Item -Path "HKCU:\Software\Classes\Molniya.Viewer\shell\open\command" -Force | Out-Null
Set-Item  -Path "HKCU:\Software\Classes\Molniya.Viewer\shell\open\command" -Value "`"$dest\molniya.exe`" `"%1`""
foreach ($e in $exts) {
    $p = "HKCU:\Software\Classes\$e\OpenWithProgids"
    New-Item -Path $p -Force | Out-Null
    Set-ItemProperty -Path $p -Name "Molniya.Viewer" -Value "" -Type String
}
Write-Host "      зарегистрировано для $($exts.Count) типов файлов" -ForegroundColor Green

# ---------------------------------------------------------------- ffmpeg
$hasFF = $false
foreach ($d in @("$env:LOCALAPPDATA\Molniya", $dest)) {
    if (Test-Path "$d\ffmpeg.exe") { $hasFF = $true }
}
if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { $hasFF = $true }

if (-not $hasFF) {
    Line
    Write-Host "ffmpeg не найден — нужен для видео и звука." -ForegroundColor Yellow
    if ($Quiet) {
        if ($DownloadFFmpeg) { $ans = "y" } else { $ans = "n" }
    } else {
        $ans = Read-Host "Скачать сейчас (~90 МБ, один раз)? [Y/n]"
    }
    if ($ans -eq "" -or $ans -eq "y" -or $ans -eq "Y" -or $ans -eq "д" -or $ans -eq "Д") {
        try {
            $zip = "$env:TEMP\ffmpeg-essentials.zip"
            Write-Host "  скачиваю..." -ForegroundColor Cyan
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $zip
            Write-Host "  распаковываю..." -ForegroundColor Cyan
            $tmp = "$env:TEMP\ffmpeg-molniya"
            if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
            Expand-Archive $zip -DestinationPath $tmp -Force
            $bin = Get-ChildItem "$tmp" -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
            if ($bin) {
                $binDir = $bin.DirectoryName
                Copy-Item "$binDir\ffmpeg.exe"  "$dest\ffmpeg.exe"  -Force
                Copy-Item "$binDir\ffprobe.exe" "$dest\ffprobe.exe" -Force
                Remove-Item $zip -Force -ErrorAction SilentlyContinue
                Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
                Write-Host "  ffmpeg установлен рядом с Молнией" -ForegroundColor Green
            } else {
                Write-Host "  не нашёл ffmpeg.exe в архиве" -ForegroundColor Red
            }
        } catch {
            Write-Host "  не получилось: $($_.Exception.Message)" -ForegroundColor Red
            Write-Host "  не страшно: первый запуск видео скачает ffmpeg сам" -ForegroundColor Yellow
        }
    } else {
        Write-Host "  пропущено — Молния скачает ffmpeg при первом открытии видео" -ForegroundColor Yellow
    }
} else {
    Write-Host "ffmpeg найден — видео и звук готовы" -ForegroundColor Green
}

# ---------------------------------------------------------------- итог
Line
Write-Host "Готово! Как пользоваться:" -ForegroundColor Green
Write-Host "  * двойной клик по фото/видео -> ПКМ -> Открыть с помощью -> Молния"
Write-Host "    (выберите один раз, можно отметить 'Всегда')"
Write-Host "  * или запустите 'molniya файл.jpg' из нового терминала"
Write-Host "  * ярлык 'Молния' уже в меню Пуск"
Write-Host ""
Write-Host "Заметка SmartScreen: exe не подписан сертификатом, поэтому при первом"
Write-Host "запуске Windows может предупредить: нажмите 'Подробнее' -> 'Выполнить в любом случае'."
Write-Host ""
if (-not $Quiet) { Read-Host "Нажмите Enter для выхода" }
