# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['gravador_leve.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('icone-gravador.ico', '.'),
        ('icone-gravador.png', '.'),
    ],
    hiddenimports=['updater', 'version', 'screen_preview', 'profile_avatar', 'icons'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'unittest',
        'pydoc',
        'doctest',
        'sqlite3',
        'xmlrpc',
        'pdb',
        'bdb',
        'difflib',
        'ftplib',
        'imaplib',
        'poplib',
        'smtplib',
        'telnetlib',
        'turtle',
        'tkinter.test',
        'test',
    ],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GravadorLeve',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icone-gravador.ico'],
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='GravadorLeve',
)
