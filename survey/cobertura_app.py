#!/usr/bin/env python3
"""
Cobertura Estimada — o programa.

Sobe o projeto e o servidor local (só 127.0.0.1) e abre a janela: o Edge
em modo aplicativo, sem barra de endereço, com um perfil só dele. Quando a
janela fecha, o programa fecha.

    CoberturaEstimada.exe                 abre (e reabre o último projeto)
    CoberturaEstimada.exe a.tif b.las     abre já com esses arquivos
    CoberturaEstimada.exe --verificar [ARQ]  confere as dependências e sai
    CoberturaEstimada.exe --sem-janela    só o servidor (mostra o endereço)
    CoberturaEstimada.exe --dados PASTA   onde guardar config e cálculos

Os dados (config.ini, o cálculo guardado de cada ERB/ERM, o perfil da
janela) ficam em %LOCALAPPDATA%\\CoberturaEstimada: reinstalar o programa
não apaga nada, e a pasta de programas não precisa aceitar gravação.
"""
import json, os, shutil, subprocess, sys, threading, time, traceback
from pathlib import Path

NOME = "CoberturaEstimada"
_ARQ_ERRO = "cobertura_erro.txt"


def _pasta_do_exe():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def pasta_dados(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--dados" in argv:
        i = argv.index("--dados")
        if i + 1 < len(argv):
            return Path(argv[i + 1]).expanduser().resolve()
    if os.environ.get("COBERTURA_DADOS"):
        return Path(os.environ["COBERTURA_DADOS"]).expanduser().resolve()
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / NOME
    return _pasta_do_exe()


def _avisar(titulo, texto):
    """Caixa de mensagem do Windows (o exe não tem console)."""
    try:
        if sys.platform.startswith("win"):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, texto, titulo, 0x10 | 0x40000)
            return
    except Exception:
        pass
    print(f"{titulo}\n{texto}", file=sys.__stderr__ or sys.stderr)


def _morrer(titulo, detalhe):
    txt = f"{titulo}\n\n{detalhe}\n"
    onde = ""
    for pasta in (pasta_dados(), _pasta_do_exe()):
        try:
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / _ARQ_ERRO).write_text(txt, encoding="utf-8")
            onde = str(pasta / _ARQ_ERRO)
            break
        except Exception:
            continue
    if "--verificar" in sys.argv[1:]:
        if sys.stdout is not None:
            print(txt)
    else:
        _avisar("Cobertura Estimada", f"{titulo}\n\n{str(detalhe).strip().splitlines()[-1]}"
                + (f"\n\nDetalhes em:\n{onde}" if onde else ""))
    sys.exit(1)


def _saidas(dados):
    """Sem console, stdout/stderr são None e um print qualquer derruba o
    programa. Vão para um log na pasta de dados."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        fh = open(dados / "cobertura.log", "a", encoding="utf-8", buffering=1)
    except Exception:
        fh = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = fh
    if sys.stderr is None:
        sys.stderr = fh


# ══════════════════ a janela ══════════════════
def _candidatos_navegador():
    win = sys.platform.startswith("win")
    out = []
    if win:
        pf = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for base in [p for p in pf if p]:
            out.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
        try:
            import winreg
            for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                for exe in ("msedge.exe", "chrome.exe"):
                    try:
                        with winreg.OpenKey(raiz, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                            out.append(Path(winreg.QueryValue(k, None)))
                    except OSError:
                        pass
        except Exception:
            pass
        for base in [p for p in pf if p]:
            out.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    else:
        for n in ("microsoft-edge", "microsoft-edge-stable", "google-chrome", "chromium",
                  "chromium-browser"):
            w = shutil.which(n)
            if w:
                out.append(Path(w))
        mac = Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
        out.append(mac)
    vistos, uteis = set(), []
    for c in out:
        k = str(c).lower()
        if k not in vistos and c.is_file():
            vistos.add(k); uteis.append(c)
    return uteis


def abrir_janela(url, dados):
    """Abre a janela e devolve o processo (ou None se caiu no navegador
    padrão, que não dá para acompanhar)."""
    perfil = dados / "janela"
    perfil.mkdir(parents=True, exist_ok=True)
    for exe in _candidatos_navegador():
        cmd = [str(exe), f"--app={url}", f"--user-data-dir={perfil}",
               "--start-maximized", "--window-size=1440,900",
               "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
               "--disable-sync", "--disable-extensions",
               "--disable-features=Translate,msEdgeSidebarV2,msUndersideButton,msHubApps"]
        try:
            flags = 0x08000000 if sys.platform.startswith("win") else 0   # CREATE_NO_WINDOW
            return subprocess.Popen(cmd, creationflags=flags, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        except Exception:
            continue
    import webbrowser
    webbrowser.open(url)
    return None


# ══════════════════ uma instância só ══════════════════
def _instancia_viva(dados):
    """Se o programa já está aberto, o endereço dele."""
    arq = dados / "instancia.json"
    try:
        d = json.loads(arq.read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{int(d['porta'])}/"
        from urllib.request import urlopen
        with urlopen(url + "api/estado", timeout=0.8) as r:
            if r.status == 200:
                return url
    except Exception:
        pass
    return None


def _marcar_instancia(dados, porta):
    try:
        (dados / "instancia.json").write_text(json.dumps({"porta": porta, "pid": os.getpid()}),
                                              encoding="utf-8")
    except Exception:
        pass


def _desmarcar_instancia(dados):
    try:
        arq = dados / "instancia.json"
        d = json.loads(arq.read_text(encoding="utf-8"))
        if d.get("pid") == os.getpid():
            arq.unlink()
    except Exception:
        pass


# ══════════════════ verificação ══════════════════
def verificar(saida=None):
    """Confere tudo o que o programa precisa, sem abrir janela. Devolve
    0/1. O exe não tem console: o resultado vai também para `saida`
    (o build lê dali)."""
    import builtins
    linhas = []

    def escreve(*a, **k):
        txt = " ".join(str(x) for x in a)
        linhas.append(txt)
        if sys.stdout is not None:
            builtins.print(txt, **k)
    try:
        return _verificar(escreve)
    finally:
        if saida:
            try:
                Path(saida).write_text("\n".join(linhas) + "\n", encoding="utf-8")
            except Exception:
                pass


def _verificar(print):
    problemas = []
    print("Verificação do Cobertura Estimada\n")
    for rot, mod in (("motor", "motor_survey"), ("cobertura", "cobertura_estimada"),
                     ("projeto", "cobertura_projeto"), ("servidor", "cobertura_servidor")):
        try:
            __import__(mod); print(f"  ok      {rot} ({mod})")
        except BaseException as e:
            print(f"  FALHOU  {rot} ({mod}): {e}"); problemas.append(mod)
    for pacote in ("numpy", "scipy", "PIL", "matplotlib", "pptx", "openpyxl"):
        try:
            __import__(pacote); print(f"  ok      {pacote}")
        except BaseException as e:
            print(f"  FALHOU  {pacote}: {e}"); problemas.append(pacote)
    try:
        import laspy, lazrs  # noqa: F401
        print("  ok      terreno LAS/LAZ (laspy + lazrs)")
    except BaseException as e:
        print(f"  FALHOU  terreno LAS/LAZ: {e}"); problemas.append("laspy")
    try:
        from rasterio import warp
        lon, lat = warp.transform("EPSG:31983", "EPSG:4326", [600000], [7900000])
        assert -45 < lon[0] < -43 and -20 < lat[0] < -18
        print("  ok      GeoTIFF e coordenadas (rasterio + proj.db)")
    except BaseException as e:
        print(f"  FALHOU  GeoTIFF/coordenadas: {e}"); problemas.append("rasterio")
    try:
        import tkinter
        r = tkinter.Tk(); r.withdraw(); r.destroy()
        print("  ok      janelas de escolher arquivo (tkinter)")
    except BaseException as e:
        print(f"  FALHOU  janelas de escolher arquivo (tkinter): {e}"); problemas.append("tkinter")
    try:
        import cobertura_servidor as cs
        web = cs.pasta_web()
        faltam = [n for n in ("index.html", "app.js", "app.css", "icone.svg") if not (web / n).is_file()]
        if faltam:
            raise FileNotFoundError(", ".join(faltam))
        print("  ok      página (cobertura_web)")
    except BaseException as e:
        print(f"  FALHOU  página: {e}"); problemas.append("cobertura_web")
    nav = _candidatos_navegador()
    print(f"  ok      janela: {nav[0].name}" if nav
          else "  aviso   Edge/Chrome não encontrado: abre no navegador padrão")
    print()
    if problemas:
        print("PROBLEMAS: " + ", ".join(problemas))
        return 1
    print("Tudo certo.")
    return 0


# ══════════════════ principal ══════════════════
def main():
    argv = sys.argv[1:]
    if "--verificar" in argv:
        i = argv.index("--verificar")
        saida = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else None
        return verificar(saida)
    dados = pasta_dados(argv)
    dados.mkdir(parents=True, exist_ok=True)
    _saidas(dados)
    sem_janela = "--sem-janela" in argv
    arquivos = []
    pula = False
    for i, a in enumerate(argv):
        if pula:
            pula = False; continue
        if a == "--dados":
            pula = True; continue
        if a.startswith("--"):
            continue
        if Path(a).exists():
            arquivos.append(str(Path(a).resolve()))

    viva = None if sem_janela else _instancia_viva(dados)
    if viva:
        # Já aberto: só mais uma janela no mesmo programa (o mesmo perfil
        # entrega para o Edge que já está rodando).
        if arquivos:
            try:
                from urllib.request import Request, urlopen
                corpo = json.dumps({"caminhos": arquivos}).encode()
                urlopen(Request(viva + "api/arquivos/adicionar", corpo,
                                {"Content-Type": "application/json"}), timeout=3).read()
            except Exception:
                pass
        abrir_janela(viva, dados)
        return 0

    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)    # diálogos nítidos
        except Exception:
            pass
    os.chdir(dados)                    # config.ini e o cache ficam na pasta de dados
    import cobertura_projeto as cp
    import cobertura_servidor as cs
    p = cp.Projeto(dados)
    if arquivos:
        p.adicionar(arquivos)
    srv = cs.Servidor(p)
    srv.iniciar()
    _marcar_instancia(dados, srv.porta)
    if p.arquivos:
        p.iniciar(p.abrir)             # reabre o último projeto (o cálculo vem do disco)

    try:
        if sem_janela:
            print(f"Cobertura Estimada em {srv.url}  (Ctrl+C para sair)", flush=True)
            while True:
                time.sleep(3600)
        proc = abrir_janela(srv.url, dados)
        inicio = time.time()
        if proc is not None:
            proc.wait()
            # Saiu na hora: o Edge entregou a janela a outro já aberto com o
            # mesmo perfil, e este processo não diz quando ela fecha.
            if time.time() - inicio > 4:
                return 0
        # Sem como acompanhar a janela: fecha quando a página para de
        # chamar. Folga grande — janela minimizada chama bem menos.
        while time.time() - srv.ultimo_pedido < 180 or p.ocupado():
            time.sleep(2)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        _desmarcar_instancia(dados)
        try:
            p.salvar_config()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        rc = main()
    except SystemExit:
        raise
    except BaseException as e:
        _morrer(f"O programa parou: {e}", traceback.format_exc())
    sys.exit(rc or 0)
