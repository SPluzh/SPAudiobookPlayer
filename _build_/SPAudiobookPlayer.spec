# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

a = Analysis(
    ['../src/main.py'],
    pathex=['../src'],
    binaries=[],
    datas=[
        ('../src/resources/bin/*.dll', 'resources/bin'),
        ('../src/resources/bin/*.exe', 'resources/bin'),
        ('../src/resources/styles/*.qss', 'resources/styles'),
        ('../src/resources/version.txt', 'resources'),
        # --- Translations ---
        ('../src/resources/translations/*.json', 'resources/translations'),
        # --- icons ---
        ('../src/resources/icons/*.png', 'resources/icons'),
        ('../src/resources/icons/*.ico', 'resources/icons'),
        ('../src/resources/icons/*.svg', 'resources/icons'),
    ],
    hiddenimports=[
        'single_instance',
        'scanner',
        'updater',
        'update_dialog',
        'taskbar_progress',
        'tags_dialog',
        'metadata_dialog',
        'opus_dialog',
        'search_utils',
        'subtitle_translator',
        'mutagen.mp3',
        'mutagen.mp4',
        'mutagen.flac',
        'mutagen.oggvorbis',
        'mutagen.wave',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PIL',
        'tkinter',
        'unittest',
        'xmlrpc',
        'pydoc',
        'lib2to3',
        'pdb',
        'distutils',
        'setuptools',
        'multiprocessing',
        'numpy',
        'matplotlib',
        'PyQt6.QtPdf',
        'PyQt6.QtNetwork',
        'PyQt6.QtQml',
        'PyQt6.QtQuick',
        'PyQt6.QtSql',
        'PyQt6.QtTest',
        'PyQt6.QtXml',
        'PyQt6.Qt3D',
        'PyQt6.QtWebEngineCore',
        'PyQt6.QtWebEngineWidgets',
        'PyQt6.QtWebChannel',
        'PyQt6.QtMultimedia',
        'PyQt6.QtMultimediaWidgets',
        'PyQt6.QtTextToSpeech',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
)

# Exclude Qt6 standard translation files (~6MB) to save space
a.datas = [x for x in a.datas if 'pyqt6/qt6/translations' not in x[1].lower().replace('\\', '/')]

# Exclude large unused binaries and root duplicates of resources/bin DLLs
_UNUSED_BINARIES = (
    'opengl32sw.dll',
    'qt6pdf.dll',
    'qt6network.dll',
    'qt6multimedia.dll',
    'qt6texttospeech.dll',
    'ffmpegmediaplugin.dll',
    'qpdf.dll',
    'qicns.dll',
    'qtga.dll',
    'qwbmp.dll',
    'qtiff.dll',
)
_ROOT_DUPLICATED_DLLS = {
    'bass.dll',
    'avcodec-61.dll',
    'avfilter-10.dll',
    'avformat-61.dll',
    'avutil-59.dll',
    'swresample-5.dll',
}
a.binaries = [
    x for x in a.binaries
    if not x[0].lower().endswith(_UNUSED_BINARIES)
    and x[0].lower().replace('\\', '/') not in _ROOT_DUPLICATED_DLLS
    and not ('pyqt6/' in x[0].lower().replace('\\', '/') and x[0].lower().endswith(('avcodec-61.dll', 'avformat-61.dll', 'avutil-59.dll', 'swscale-8.dll', 'swresample-5.dll')))
]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SP Audiobook Player',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon='../src/resources/icons/app_icon.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=['bass.dll', 'bass_fx.dll'],
    name='SP Audiobook Player',
)
