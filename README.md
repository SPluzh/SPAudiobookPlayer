<img width="802" height="491" alt="vmplayer_iQCphJnwdk" src="https://github.com/user-attachments/assets/ab63c81c-cd2b-487d-93c8-47cc360565c4" />

# SP Audiobook Player

Offline audiobook player for Windows and Linux. It provides library scanning, playback progress tracking, bookmarks, resume playback, and support for multiple audio formats and interface languages.

[![Python](https://img.shields.io/badge/Python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![PyQt6](https://img.shields.io/badge/PyQt6-6.6.0+-green.svg)](https://pypi.org/project/PyQt6/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-lightgrey.svg)](#installation)
[![Latest Release](https://img.shields.io/github/v/release/SPluzh/SPAudiobookPlayer)](https://github.com/SPluzh/SPAudiobookPlayer/releases)
[![Latest Release Downloads](https://img.shields.io/github/downloads/SPluzh/SPAudiobookPlayer/latest/total)](https://github.com/SPluzh/SPAudiobookPlayer/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/SPluzh/SPAudiobookPlayer/total)](https://github.com/SPluzh/SPAudiobookPlayer/releases)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

**English** | [Русский](#sp-audiobook-player-ru)

---

![](attachments/SP_Audiobook_Player_lpfBcdlMAz.gif)


## Features

### Playback & Audio
- **Multi-format support**: Plays MP3, M4A, M4B, OGG, FLAC, WAV, OPUS, APE, M3U/M3U8, and CUE playlists.
- **Audio Engine**: Powered by BASS library for high-quality audio and independent pitch control (±12 semitones).
- **Speed Control**: Adjust playback speed from 0.50× to 3.00× in 0.05× steps.
- **Navigation**: Quick track skip, rewind/forward (10s/60s), taskbar progress & thumbnail controls (Windows), and MPRIS2 media widget / dock progress (Linux).
- **Visualizer**: Real-time spectrum visualization directly on the play button.

### Library Management
- **Smart Scanning**: Automatically indexes directories and groups files into books by folder.
- **Metadata & Tags**: Reads and edits tags (author, narrator, custom tags) and extracts cover art.
- **Search & Filters**: Quick search and filtering by status (Started, Finished, Recently Added, Favorites).
- **Batch Operations**: Edit tags, assign metadata, toggle favorite, or convert to Opus for multiple books at once.
- **Easy Importing**: Supports drag-and-drop file adding and merging multiple folders into a single book.

### Progress & Bookmarks
- **Auto-Save**: Saves playback position per book and restores the last active session on startup.
- **Visual Progress**: Progress bars on cover thumbnails and memory of expanded folders.
- **Bookmarks**: Custom bookmarks with visual indicators on the main progress bar.
- **Smart Auto-Rewind**: Rewinds slightly after a pause to help you regain context.

### Voice & Audio Enhancement
- **Voice Clean-Up**: Built-in De-Esser (reduces sibilance), **RNNoise** Noise Suppression (Windows VST and Linux LADSPA bridge), and Dynamic Compressor.
- **Volume Boost**: Amplifies quiet recordings up to 400%.
- **Mono Downmix**: Merges stereo channels into mono for single-earbud listening.

### User Interface
- **Aesthetic Customization**: Fully customizable color palette (accent, background, text, borders) and adjustable icon thickness with real-time live preview.
- **Dual-Pane Layout**: Library browser on the left, player controls and settings on the right.
- **Multilingual**: Fully localized into 16 languages (Arabic, Armenian, Chinese, English, French, German, Hindi, Indonesian, Japanese, Korean, Portuguese, Russian, Spanish, Thai, Turkish, and Vietnamese).

### Keyboard Shortcuts
| Action | Key |
| :--- | :--- |
| **Play / Pause** | `Space` or `Media Play/Pause` |
| **Stop** | `Media Stop` |
| **Previous / Next File** | `[` / `]` |
| **Rewind / Forward 10s** | `Left` / `Right` or `Media Prev` / `Next` |
| **Rewind / Forward 60s** | `Shift` + `Left` / `Right` |
| **Volume +/- 5%** | `Shift` + `Up` / `Down` |
| **Speed +/- 0.05x** | `Up` / `Down` |
| **Scan Library** | `Ctrl` + `R` |
| **Settings** | `Ctrl` + `,` |
| **Listening Statistics** | `Ctrl` + `T` |
| **Reveal Current Audiobook** | `L` |
| **Expand All Folders** | `E` |
| **Collapse All Folders** | `W` |
| **Toggle Minimal Interface** | `P` |
| **Toggle Always on Top** | `T` |

> [!NOTE]
> Multimedia keys (`Play`, `Pause`, `Stop`, `Next`, `Prev`) are **global** on both Windows and Linux (via MPRIS2 on Wayland/GNOME/KDE and X11 `XGrabKey` fallback) and work even when the application is minimized or not in focus.


## Installation

### Option 1: Download Executable (Recommended)
You can download the latest version from the [Releases](../../releases) page in one of the following formats:

**Windows:**
- **Installer (Recommended)**: Download and run `SP_Audiobook_Player_Setup_vX.X.X.exe` to install the player.
- **Portable Version**: Download the `.zip` archive (`SP_Audiobook_Player_vX.X.X.zip`), extract it to any desired folder, and run `SP Audiobook Player.exe`.

**Linux (`x86_64`):**
- **AppImage (Recommended)**:
  1. Install `ffmpeg` (required for M4B chapters and Opus conversion):
     ```bash
     sudo apt install ffmpeg
     ```
  2. Make the AppImage executable and run it:
     ```bash
     chmod +x SP_Audiobook_Player_v*_linux_x86_64.AppImage
     ./SP_Audiobook_Player_v*_linux_x86_64.AppImage
     ```
  3. **Ubuntu 24.04+**: If the AppImage does not start directly because `libfuse2` is missing, install `libfuse2t64` (`sudo apt install libfuse2t64`) or run with `--appimage-extract-and-run`.
  4. **Desktop integration (icon & menu entry)**: To show the `.AppImage` icon in your file manager and GNOME/Ubuntu application menu, integrate it using **Gear Lever** / **AppImageLauncher** (or place a `.desktop` file in `~/.local/share/applications/`).
- **Archive (`.tar.gz`)**: Download `SP_Audiobook_Player_v*_linux_x86_64.tar.gz`, extract it, and run `./SPAudiobookPlayer`.

### Updates (Auto & Manual)
SP Audiobook Player supports **in-place auto-update** on **Windows** (installed or portable `.zip`) and **Linux AppImage** (when located in a writable directory). If auto-update doesn't work or you prefer to update manually:

- **Windows — Installer (Recommended)**: Download and run the latest installer (`SP_Audiobook_Player_Setup_vX.X.X.exe`). It will automatically and safely update all files.
- **Windows — ZIP Archive**:
  1. Download the latest `.zip` archive from the [Releases](../../releases) page.
  2. **Close** SP Audiobook Player if it's running.
  3. Extract the archive **into the existing application folder** with file replacement.
- **Linux — AppImage / `.tar.gz`**: Replace the `.AppImage` file (and `chmod +x`) or extract the new `.tar.gz` archive over the existing folder. User data in `~/.local/share/SPAudiobookPlayer/` is not affected.

> [!IMPORTANT]
> Do **not** delete or overwrite the `data` folder and `settings.ini` file — they contain your library, progress, and settings. Both the installer and extracting the archive on top of the existing installation will safely update all application files while keeping your data intact.


<details>
<summary>Run from Source & Building</summary>

### Prerequisites
- Python 3.8+
- Git
- **Linux (`x86_64`) system packages:**
  ```bash
  sudo apt install -y python3-venv python3-dev libxcb-cursor0 libxkbcommon-x11-0 libegl1 libgl1 libpulse0 ffmpeg
  # Optional: espeak-ng (for subtitle translator TTS), gcc (only if rebuilding libsp_rnnoise_bridge.so)
  ```

### 1. Clone & Setup
```bash
git clone https://github.com/SPluzh/SPAudiobookPlayer.git
cd SPAudiobookPlayer
pip install -r requirements.txt
```

### 2. Run Application
```bash
python src/main.py
```

### 3. Build Executable (Optional)
- **Windows** (standalone EXE via PyInstaller):
  ```bat
  cd _build_
  __build.bat
  ```
- **Linux (`x86_64`)** (AppImage + `.tar.gz` or `onedir`):
  ```bash
  ./_build_/build_linux.sh appimage
  # or: ./_build_/build_linux.sh onedir
  ```
Artifacts will be created in `_build_/dist/`.

> **Windows FFmpeg fallback:** If the automatic download fails, you can download `ffmpeg-release-essentials.zip` from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/), extract `ffmpeg.exe` and `ffprobe.exe`, and place them as follows:
> - **Running from source**: `src/resources/bin/`
> - **Using the built version**:
>   ```text
>   SP Audiobook Player/
>   ├── SP Audiobook Player.exe
>   └── _internal/resources/bin/
>       ├── ffmpeg.exe
>       └── ffprobe.exe
>   ```
</details>

## Usage

### First Launch
1. On first launch, open **Settings** (Menu → Settings)
2. Specify the path to your audiobook library
3. Click **"Scan library"** to index your audiobooks:
   - **Windows**: Missing `ffmpeg.exe` / `ffprobe.exe` are downloaded automatically into `_internal/resources/bin/` (or you can install `ffprobe` via **"Check/Update ffprobe"**).
   - **Linux**: Uses system `ffmpeg` and `ffprobe` (`sudo apt install ffmpeg`).

> **Windows manual FFmpeg setup:** If the automatic download fails, you can download `ffmpeg-release-essentials.zip` from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/), extract `ffmpeg.exe` and `ffprobe.exe`, and place them as follows:
> ```text
> SP Audiobook Player/
> ├── SP Audiobook Player.exe
> └── _internal/resources/bin/
>     ├── ffmpeg.exe
>     └── ffprobe.exe
> ```

### Playing Audiobooks
- **Double-click** on an audiobook to start playing
- **Right-click** for context menu options (Play, Mark as Read, Open Folder)
- Use the **player controls** on the right panel to control playback
- Your progress is **automatically saved** when you switch books or close the app

### Library Organization
Your audiobooks should be organized in folders, with each audiobook in its own directory. The player **supports any folder hierarchy** - you can organize books by authors, series, or any nested structure:

**Simple structure:**
```
Audiobooks/
├── Author - Book Title [Narrator]/
│   ├── 01 - Chapter 1.mp3
│   ├── 02 - Chapter 2.mp3
│   └── cover.jpg
└── Another Author - Another Book [Narrator]/
    ├── Part 01.m4b
    └── Part 02.m4b
```

**Hierarchical structure (Authors → Series → Books):**
```
Audiobooks/
├── Author Name/
│   ├── Series Name/
│   │   ├── Author - Book Title [Narrator]/
│   │   │   ├── 01 - Chapter 1.mp3
│   │   │   ├── 02 - Chapter 2.mp3
│   │   │   └── cover.jpg
│   │   └── Author - Book 2 Title [Narrator]/
│   │       └── audiobook.m4b
│   └── Standalone Book/
│       └── Part 01.mp3
└── Another Author/
    └── Book Title/
        └── file.mp3
```

The scanner will automatically find all audiobooks regardless of nesting depth.

## Acknowledgments

- **[BASS Audio Library](https://www.un4seen.com/)**: High-quality audio playback
- **[BASS_VST](https://www.un4seen.com/)**: VST effects support for BASS
- **PyQt6**: Modern GUI framework
- **Mutagen**: Audio metadata reading
- **[FFmpeg/ffprobe](https://ffmpeg.org/)**: Advanced metadata extraction and audio conversion
- **[RNNoise](https://github.com/werman/noise-suppression-for-voice)**: Intelligent noise suppression
- **[Lucide Icons](https://lucide.dev/)**: Clean and consistent icon toolkit
- **[abopus](https://github.com/kadykov/abopus)**: Basis for the built-in Opus converter logic

---

<a name="sp-audiobook-player-ru"></a>

# SP Audiobook Player (RU)

[English](#sp-audiobook-player) | **Русский**

---

Оффлайн-плеер аудиокниг для Windows и Linux. Поддерживает автоматическое сканирование библиотеки, отслеживание прогресса воспроизведения для каждой книги, закладки, возобновление прослушивания, а также работу с различными аудиоформатами и языками интерфейса.

![](attachments/SP_Audiobook_Player_lpfBcdlMAz.gif)

## Возможности

### Воспроизведение и звук
- **Поддержка форматов**: Воспроизведение MP3, M4A, M4B, OGG, FLAC, WAV, OPUS, APE, плейлистов M3U/M3U8 и CUE.
- **Аудиодвижок**: Высокое качество звука на базе BASS и независимое изменение тона (±12 полутонов).
- **Регулировка скорости**: Изменение темпа воспроизведения от 0.50× до 3.00× с шагом 0.05×.
- **Навигация**: Быстрый переход по трекам, шаг 10/60 секунд, прогресс и кнопки управления в панели задач (Windows), а также медиа-виджет MPRIS2 и прогресс в доке (Linux).
- **Визуализатор**: Спектр звука в реальном времени прямо на кнопке воспроизведения.

### Управление библиотекой
- **Умное сканирование**: Автоматический поиск папок и группировка файлов в книги.
- **Метаданные и теги**: Чтение и редактирование тегов (автор, чтец, свои теги), извлечение обложек.
- **Поиск и фильтры**: Быстрый поиск и фильтрация (недавно добавленные, в процессе, прочитанные, избранные).
- **Пакетные операции**: Редактирование тегов, смена статуса или конвертация в Opus для нескольких книг за раз.
- **Простой импорт**: Поддержка Drag & Drop и объединения папок в одну аудиокнигу.

### Прогресс и закладки
- **Автосохранение**: Запоминание позиции для каждой книги и восстановление сессии при запуске.
- **Визуальный прогресс**: Индикаторы прослушивания на обложках и запоминание раскрытых папок.
- **Закладки**: Создание закладок с отметками на шкале воспроизведения.
- **Умная перемотка**: Автоматический откат назад после паузы для восстановления контекста.

### Улучшение голоса и аудио
- **Очистка речи**: Встроенный De-Esser (борьба со свистом), шумоподавление **RNNoise** (Windows VST и Linux LADSPA-мост) и компрессор динамического диапазона.
- **Усиление звука**: Увеличение громкости тихих записей до 400%.
- **Моно-сведение**: Сведение стереоканалов в моно для удобного прослушивания с одним наушником.

### Интерфейс пользователя
- **Кастомизация оформления**: Полная настройка цветовой палитры (акцент, фон, текст, границы) и толщины линий с мгновенным предпросмотром.
- **Двухпанельный вид**: Дерево библиотеки слева, управление воспроизведением справа.
- **Локализация**: Полная поддержка 16 языков интерфейса (английский, арабский, армянский, вьетнамский, испанский, индонезийский, китайский, корейский, немецкий, португальский, русский, тайский, турецкий, французский, хинди и японский).

### Горячие клавиши
| Действие | Клавиша |
| :--- | :--- |
| **Воспр. / Пауза** | `Пробел` или `Media Play/Pause` |
| **Стоп** | `Media Stop` |
| **Пред. / След. файл** | `[` / `]` |
| **Назад / Вперёд 10с** | `Влево` / `Вправо` или `Media Prev` / `Next` |
| **Назад / Вперёд 60с** | `Shift` + `Влево` / `Вправо` |
| **Громкость +/- 5%** | `Shift` + `Вверх` / `Вниз` |
| **Скорость +/- 0.05x** | `Вверх` / `Вниз` |
| **Сканировать** | `Ctrl` + `R` |
| **Настройки** | `Ctrl` + `,` |
| **Статистика прослушивания** | `Ctrl` + `T` |
| **Показать текущую книгу** | `L` |
| **Раскрыть все папки** | `E` |
| **Свернуть все папки** | `W` |
| **Компактный вид** | `P` |
| **Поверх всех окон** | `T` |

> [!NOTE]
> Мультимедийные клавиши (`Play`, `Pause`, `Stop`, `Next`, `Prev`) работают **глобально** как на Windows, так и на Linux (через MPRIS2 на Wayland/GNOME/KDE и `XGrabKey` fallback на X11), даже когда приложение свёрнуто или находится не в фокусе.


## Установка

### Вариант 1: Скачать исполняемый файл (рекомендуется)
На странице [Releases](../../releases) доступны сборки для Windows и Linux:

**Windows:**
- **Установщик (рекомендуется)**: Скачайте и запустите `SP_Audiobook_Player_Setup_vX.X.X.exe` для полноценной установки плеера в систему.
- **Портативная версия**: Скачайте `.zip` архив (`SP_Audiobook_Player_vX.X.X.zip`), распакуйте его в любую удобную папку и запустите `SP Audiobook Player.exe`.

**Linux (`x86_64`):**
- **AppImage (рекомендуется)**:
  1. Установите `ffmpeg` (требуется для извлечения глав M4B и конвертации в Opus):
     ```bash
     sudo apt install ffmpeg
     ```
  2. Сделайте файл исполняемым и запустите его:
     ```bash
     chmod +x SP_Audiobook_Player_v*_linux_x86_64.AppImage
     ./SP_Audiobook_Player_v*_linux_x86_64.AppImage
     ```
  3. **Ubuntu 24.04+**: Если AppImage не запускается напрямую из-за отсутствия `libfuse2`, установите `libfuse2t64` (`sudo apt install libfuse2t64`) либо запускайте с флагом `--appimage-extract-and-run`.
  4. **Интеграция в систему (иконка и меню приложений)**: Чтобы иконка `.AppImage`-файла отображалась в файловом менеджере и в меню приложений GNOME/Ubuntu, рекомендуется интегрировать его через **Gear Lever** / **AppImageLauncher** (или создать `.desktop`-файл в `~/.local/share/applications/`).
- **Архив (`.tar.gz`)**: Скачайте `SP_Audiobook_Player_v*_linux_x86_64.tar.gz`, распакуйте и запустите `./SPAudiobookPlayer`.

### Обновление (автоматическое и ручное)
SP Audiobook Player поддерживает **автоматическое обновление на месте** на **Windows** (установленная и портативная `.zip` версии) и **Linux AppImage** (если файл находится в записываемой директории). Если авто-обновление не работает или вы предпочитаете обновлять вручную:

- **Windows — Установщик (рекомендуется)**: Скачайте и запустите последний установщик (`SP_Audiobook_Player_Setup_vX.X.X.exe`). Он автоматически и безопасно обновит все файлы приложения.
- **Windows — ZIP-архив**:
  1. Скачайте последний `.zip` архив со страницы [Releases](../../releases).
  2. **Закройте** SP Audiobook Player, если он запущен.
  3. Распакуйте архив **в существующую папку приложения** с заменой файлов.
- **Linux — AppImage / `.tar.gz`**: Замените файл `.AppImage` (и выполните `chmod +x`) или распакуйте новый `.tar.gz` архив поверх существующей папки. Пользовательские данные в `~/.local/share/SPAudiobookPlayer/` не затрагиваются.

> [!IMPORTANT]
> **Не** удаляйте и не перезаписывайте папку `data` и файл `settings.ini` — в них хранятся ваша библиотека, прогресс прослушивания и настройки. Как установщик, так и распаковка архива поверх существующей установки безопасно обновят все файлы приложения, сохранив ваши данные.


<details>
<summary>Запуск из исходников и сборка</summary>

### Предварительные условия
- Python 3.8+
- Git
- **Системные зависимости для Linux (`x86_64`):**
  ```bash
  sudo apt install -y python3-venv python3-dev libxcb-cursor0 libxkbcommon-x11-0 libegl1 libgl1 libpulse0 ffmpeg
  # Опционально: espeak-ng (озвучка TTS в переводчике субтитров), gcc (если пересобирать libsp_rnnoise_bridge.so)
  ```

### 1. Клонирование и настройка
```bash
git clone https://github.com/SPluzh/SPAudiobookPlayer.git
cd SPAudiobookPlayer
pip install -r requirements.txt
```

### 2. Запуск приложения
```bash
python src/main.py
```

### 3. Сборка (опционально)
- **Windows** (автономный EXE через PyInstaller):
  ```bat
  cd _build_
  __build.bat
  ```
- **Linux (`x86_64`)** (AppImage + `.tar.gz` или `onedir`):
  ```bash
  ./_build_/build_linux.sh appimage
  # или: ./_build_/build_linux.sh onedir
  ```
Артефакты будут созданы в `_build_/dist/`.

> **Ручная установка FFmpeg для Windows:** Если автоматическая загрузка не удалась, вы можете скачать `ffmpeg-release-essentials.zip` с сайта [gyan.dev](https://www.gyan.dev/ffmpeg/builds/), извлечь `ffmpeg.exe` и `ffprobe.exe` и разместить их следующим образом:
> - **Запуск из исходников**: `src/resources/bin/`
> - **Для собранной версии**:
> ```text
> SP Audiobook Player/
> ├── SP Audiobook Player.exe
> └── _internal/resources/bin/
>     ├── ffmpeg.exe
>     └── ffprobe.exe
> ```
</details>

## Использование

### Первый запуск
1. При первом запуске откройте **Настройки** (Меню → Настройки)
2. Укажите путь к вашей библиотеке аудиокниг
3. Нажмите **"Сканировать библиотеку"** для индексации аудиокниг:
   - **Windows**: Недостающие `ffmpeg.exe` / `ffprobe.exe` будут скачаны автоматически в `_internal/resources/bin/` (или установите `ffprobe` через **"Проверить/Обновить ffprobe"**).
   - **Linux**: Используются системные `ffmpeg` и `ffprobe` (`sudo apt install ffmpeg`).

> **Ручная установка FFmpeg (Windows):** Если автоматическая загрузка не удалась, вы можете скачать `ffmpeg-release-essentials.zip` с сайта [gyan.dev](https://www.gyan.dev/ffmpeg/builds/), извлечь `ffmpeg.exe` и `ffprobe.exe` и разместить их следующим образом:
> ```text
> SP Audiobook Player/
> ├── SP Audiobook Player.exe
> └── _internal/resources/bin/
>     ├── ffmpeg.exe
>     └── ffprobe.exe
> ```

### Воспроизведение аудиокниг
- **Двойной клик** по аудиокниге для начала воспроизведения
- **Правый клик** для контекстного меню (Воспроизвести, Отметить прочитанным, Открыть папку)
- Используйте **элементы управления плеером** на правой панели для управления воспроизведением
- Ваш прогресс **автоматически сохраняется** при переключении книг или закрытии приложения

### Организация библиотеки
```
Audiobooks/
├── Автор - Название книги [Чтец]/
│   ├── 01 - Глава 1.mp3
│   ├── 02 - Глава 2.mp3
│   └── cover.jpg
└── Другой автор - Другая книга [Чтец]/
    ├── Часть 01.m4b
    └── Часть 02.m4b
```

**Иерархическая структура (Авторы → Циклы → Книги):**
```
Audiobooks/
├── Имя автора/
│   ├── Название цикла/
│   │   ├── Автор - Название [Чтец]/
│   │   │   ├── 01 - Глава 1.mp3
│   │   │   ├── 02 - Глава 2.mp3
│   │   │   └── cover.jpg
│   │   └── Автор - Название [Чтец]/
│   │       └── audiobook.m4b
│   └── Отдельная книга/
│       └── Часть 01.mp3
└── Другой автор/
    └── Название книги/
        └── file.mp3
```


Сканер автоматически найдёт все аудиокниги вне зависимости от глубины вложенности.

## Благодарности

- **[BASS Audio Library](https://www.un4seen.com/)**: Высококачественное воспроизведение аудио
- **[BASS_VST](https://www.un4seen.com/)**: Поддержка VST-эффектов для BASS
- **PyQt6**: Современный фреймворк для GUI
- **Mutagen**: Чтение метаданных аудио
- **[FFmpeg/ffprobe](https://ffmpeg.org/)**: Расширенное извлечение метаданных и конвертация аудио
- **[RNNoise](https://github.com/werman/noise-suppression-for-voice)**: Интеллектуальное шумоподавление
- **[Lucide Icons](https://lucide.dev/)**: Современный набор векторных иконок
- **[abopus](https://github.com/kadykov/abopus)**: Основа для логики встроенного конвертера Opus

---

<div align="center">
Made with ❤️ for audiobook lovers
</div>
