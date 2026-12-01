# PyInstaller spec do Cobertura Estimada — o programa de cobertura:
# arquivos de terreno e imagem entram, o mapa sai na tela.
#
# Use:  python -m PyInstaller --noconfirm --clean build/cobertura_estimada.spec
#
# O motivo de cada escolha:
#
#  * console=False: a janela é o Edge em modo aplicativo; um console preto
#    atrás dela só confundiria. Por isso o erro de partida vai para
#    %LOCALAPPDATA%\CoberturaEstimada\cobertura_erro.txt e numa caixa de
#    mensagem, e o `--verificar` grava o resultado em arquivo.
#  * cobertura_web vai como DADO: é a página (html, js, css, ícone).
#  * rajant_api FICA DE FORA (excludes): este programa não fala com rádio
#    nenhum. Sem a biblioteca no pacote, nem por engano.
#  * tkinter entra explícito: são as janelas de escolher arquivo e pasta.
#  * rasterio leva GDAL e PROJ, e os dados deles (proj.db) têm de ir
#    junto; o `--verificar` do fim do build confere a conversão de
#    coordenadas.
import os

datas = [(os.path.join("..", "cobertura_web"), "cobertura_web")]
if os.path.isdir(os.path.join("..", "marca")):
    datas.append((os.path.join("..", "marca"), "marca"))     # logo dos slides
mods = []
try:
    from PyInstaller.utils.hooks import collect_data_files, collect_submodules
    datas += collect_data_files("rasterio")
    mods = collect_submodules("rasterio") + collect_submodules("laspy") + ["lazrs"]
except Exception:
    pass

a = Analysis(
    ["../cobertura_app.py"],
    pathex=[".."],
    binaries=[],
    datas=datas,
    hiddenimports=["cobertura_projeto", "cobertura_servidor", "cobertura_estimada",
                   "motor_survey", "affine",
                   "scipy.ndimage", "scipy.special",
                   "tkinter", "tkinter.filedialog", "tkinter.constants",
                   "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont",
                   "pptx", "openpyxl", "matplotlib.backends.backend_agg"] + mods,
    hookspath=[],
    runtime_hooks=[],
    excludes=["rajant_api", "grpc", "grpcio", "grpcio_tools",
              "PyQt5", "PyQt6", "PySide2", "PySide6",
              "IPython", "jupyter", "notebook", "pytest", "sphinx"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="CoberturaEstimada",
    icon="cobertura.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False,
    upx=False,
    name="CoberturaEstimada",
)
