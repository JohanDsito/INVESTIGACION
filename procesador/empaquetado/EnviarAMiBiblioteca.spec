# Receta de PyInstaller para el programa del PC del cliente (CLAUDE.md §20, tarea 5).
# Modo carpeta (onedir), sin consola. La lanza construir.py; no se usa sola.
# Las copias del runtime de Visual C++ que PyInstaller recoge se quitan: las pone el paquete oficial
# de Microsoft, que el instalador ejecuta solo si falta (decisión del 29 dic. 2026, opción A).
import os
import re

# Icono propio del proyecto (empaquetado/icono.py): en el .exe (y por tanto en los accesos directos) y en la
# ventana, que lo carga desde processor/desktop/icono.ico.
ICON = os.path.join(SPECPATH, os.pardir, "src", "processor", "desktop", "icono.ico")
VC_RUNTIME = re.compile(r"^(vcruntime140(_1)?|msvcp140(_\d+|_atomic_wait|_codecvt_ids)?|vcomp140|concrt140)\.dll$", re.I)

a = Analysis(
    [os.path.join(SPECPATH, "lanzador.py")],
    pathex=[],
    binaries=[],
    datas=[(ICON, "processor/desktop")],
    hiddenimports=[],
    excludes=["pytest", "_pytest", "pip", "setuptools", "pkg_resources", "unittest", "pydoc", "test", "lib2to3"],
    noarchive=False,
)
a.binaries = [b for b in a.binaries if not VC_RUNTIME.match(b[0].replace("\\", "/").rsplit("/", 1)[-1])]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="EnviarAMiBiblioteca",
    console=False,
    upx=False,
    version=os.environ["ENVIAR_VERSION_INFO"],
    icon=ICON,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="EnviarAMiBiblioteca")
