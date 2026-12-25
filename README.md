# molniya-player

Готовая Windows x64-сборка: [molniya-win64.zip](molniya-win64.zip).

- Запустите `molniya.exe` напрямую: показывается только GUI плеера; дочерние процессы, включая `ffmpeg`, `ffprobe` и `cmd.exe`, запускаются без окна консоли.
- Для скрытой установки без вопросов запустите `install.vbs`. `install.bat` оставлен для диагностики в терминале.
- Если ffmpeg не установлен, плеер скачает его при первом открытии видео. Для установки сразу без CMD: `wscript.exe install.vbs -download-ffmpeg`.

Исходников плеера в архиве нет. `tools/hide_windows.py` воспроизводит патч предоставленного EXE; проверка: `python3 -B -m unittest discover -s tests -v`.
