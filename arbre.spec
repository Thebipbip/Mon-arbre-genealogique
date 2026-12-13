# -*- mode: python -*-
# Construction PyInstaller pour Windows et macOS : pyinstaller --noconfirm --clean arbre.spec
# Les noms de fichiers (ArbreGenealogique.exe, « Arbre genealogique.app ») ne changent pas,
# pour que les mises à jour automatiques retrouvent l'installation existante.
import re
import sys

from PyInstaller.utils.hooks import collect_all

NOM = "Mon arbre généalogique"
VERSION = re.search(r'VERSION = "(.+?)"', open("app/version.py", encoding="utf-8").read()).group(1)
WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"

datas = [("ui", "ui")]
binaries, hidden = [], []
d, b, h = collect_all("duckdb")
datas += d; binaries += b; hidden += h
for paquet in ["pypdfium2", "pypdfium2_raw"] + (["winrt"] if WIN else []):
    try:
        d, b, h = collect_all(paquet)
        datas += d; binaries += b; hidden += h
    except Exception:
        pass
if WIN:
    hidden.append("clr")
if MAC:
    hidden += ["Vision", "Quartz", "Foundation"]

a = Analysis(["arbre_genealogique.py"], datas=datas, binaries=binaries, hiddenimports=hidden)
pyz = PYZ(a.pure)

version_info = None
if WIN:
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                     StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    nums = tuple(int(x) for x in VERSION.split(".")) + (0,)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[StringFileInfo([StringTable("040C04B0", [
                  StringStruct("CompanyName", "Aurélien Lefebvre"),
                  StringStruct("FileDescription", NOM),
                  StringStruct("FileVersion", VERSION),
                  StringStruct("InternalName", "ArbreGenealogique"),
                  StringStruct("OriginalFilename", "ArbreGenealogique.exe"),
                  StringStruct("ProductName", NOM),
                  StringStruct("ProductVersion", VERSION),
                  StringStruct("LegalCopyright", "Créé par Aurélien Lefebvre")])]),
              VarFileInfo([VarStruct("Translation", [0x040C, 1200])])])

nom_exe = "ArbreGenealogique" if WIN else "Arbre genealogique"
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=nom_exe, console=False,
          icon="icones/app.ico" if WIN else "icones/app.icns", version=version_info)
coll = COLLECT(exe, a.binaries, a.datas, name=nom_exe)

if MAC:
    app = BUNDLE(coll, name="Arbre genealogique.app", icon="icones/app.icns",
                 bundle_identifier="fr.arbre-genealogique.app",
                 info_plist={"CFBundleName": NOM, "CFBundleDisplayName": NOM,
                             "CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION,
                             "NSHighResolutionCapable": True, "LSMinimumSystemVersion": "11.0",
                             "NSHumanReadableCopyright": "Créé par Aurélien Lefebvre"})
