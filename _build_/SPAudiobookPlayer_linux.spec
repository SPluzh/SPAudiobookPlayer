# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

a = Analysis(
    ['../src/main.py'],
    pathex=['../src'],
    binaries=[],
    datas=[
        ('../src/resources/bin/linux/*.so', 'resources/bin/linux'),
        ('../src/resources/styles/*.qss', 'resources/styles'),
        ('../src/resources/version.txt', 'resources'),
        # --- Translations ---
        ('../src/resources/translations/*.json', 'resources/translations'),
        # --- Icons ---
        ('../src/resources/icons/*.png', 'resources/icons'),
        ('../src/resources/icons/*.svg', 'resources/icons'),
    ],
    hiddenimports=[
        'single_instance',
        'mpris_service',
        'scanner',
        'updater',
        'update_dialog',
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
        'comtypes',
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
    noarchive=False,
    cipher=block_cipher,
)

# Exclude Qt6 standard translation files to save space
a.datas = [
    x for x in a.datas
    if 'pyqt6/qt6/translations' not in x[1].lower().replace('\\', '/')
]

_UNUSED_BINARIES = (
    'libqt6pdf.so',
    'libqt6network.so',
    'libqt6multimedia.so',
    'libqt6texttospeech.so',
    'libffmpegmediaplugin.so',
    'libqpdf.so',
    'libqicns.so',
    'libqtga.so',
    'libqwbmp.so',
    'libqtiff.so',
    'libgtk-3',
    'libgdk-3',
    'libgio-2.0',
    'libqgtk3.so',
)
a.binaries = [
    x for x in a.binaries
    if not any(u in x[0].lower() for u in _UNUSED_BINARIES)
]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SPAudiobookPlayer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon='../src/resources/icons/app_icon.png',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name='SPAudiobookPlayer',
)
