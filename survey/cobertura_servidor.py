#!/usr/bin/env python3
"""
Cobertura Estimada — o servidor local que liga a página ao projeto.

Só atende 127.0.0.1: a página roda na janela do Edge (modo aplicativo) na
mesma máquina. JSON para o que é dado, PNG para as imagens; nada sai do
computador.
"""
import json, os, sys, threading, time, traceback, mimetypes
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote

import cobertura_projeto as cp


def pasta_web():
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "cobertura_web"


_dialogo = threading.Lock()


def escolher(tipo="arquivos", titulo=None, inicial=None):
    """A janela de escolha do Windows (pelo tkinter, que vem no Python).
    Devolve a lista de caminhos (vazia se cancelar)."""
    with _dialogo:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        try:
            if tipo == "pasta":
                p = filedialog.askdirectory(parent=root, title=titulo or "Pasta",
                                            initialdir=inicial or None)
                return [p] if p else []
            if tipo == "salvar":
                p = filedialog.asksaveasfilename(
                    parent=root, title=titulo or "Salvar planilha", initialdir=inicial or None,
                    defaultextension=".csv", initialfile="infraestrutura.csv",
                    filetypes=[("Planilha CSV", "*.csv")])
                return [p] if p else []
            ps = filedialog.askopenfilenames(
                parent=root, title=titulo or "Arquivos", initialdir=inicial or None,
                filetypes=[("Todos os suportados",
                            "*.tif *.tiff *.las *.laz *.kmz *.kml *.csv *.json"),
                           ("Imagem GeoTIFF", "*.tif *.tiff"), ("Terreno LAS/LAZ", "*.las *.laz"),
                           ("Áreas KMZ/KML", "*.kmz *.kml"), ("Planilha / MeshMapper", "*.csv"),
                           ("MeshMapper", "*.json *.kmz"), ("Todos", "*.*")])
            return list(ps or [])
        finally:
            root.destroy()


def abrir_no_sistema(caminho):
    import subprocess
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(caminho))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(caminho)])
        else:
            subprocess.Popen(["xdg-open", str(caminho)])
        return True
    except Exception:
        return False


class Servidor:
    def __init__(self, projeto, porta=0, dialogos=True):
        self.projeto = projeto
        self.dialogos = dialogos
        self.ultimo_pedido = time.time()
        srv = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _envia(self, codigo, corpo, tipo="application/json; charset=utf-8"):
                if isinstance(corpo, (dict, list)) or corpo is None:
                    corpo = json.dumps(corpo, ensure_ascii=False, default=_json).encode("utf-8")
                elif isinstance(corpo, str):
                    corpo = corpo.encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(corpo)

            def _corpo(self):
                n = int(self.headers.get("Content-Length") or 0)
                if not n:
                    return {}
                return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

            def do_GET(self):
                srv.ultimo_pedido = time.time()
                u = urlparse(self.path)
                q = {k: v[-1] for k, v in parse_qs(u.query).items()}
                try:
                    if u.path in ("/", "/index.html"):
                        return self._arquivo("index.html")
                    if u.path.startswith("/static/"):
                        return self._arquivo(unquote(u.path[len("/static/"):]))
                    r = srv.get(u.path, q)
                    if r is None:
                        return self._envia(404, {"erro": "não encontrado"})
                    if isinstance(r, bytes):
                        return self._envia(200, r, "image/png")
                    return self._envia(200, r)
                except Exception as e:
                    return self._envia(500, {"erro": str(e), "detalhe": traceback.format_exc()})

            def do_POST(self):
                srv.ultimo_pedido = time.time()
                u = urlparse(self.path)
                try:
                    r = srv.post(u.path, self._corpo())
                    if r is None:
                        return self._envia(404, {"erro": "não encontrado"})
                    return self._envia(200, r)
                except Exception as e:
                    return self._envia(500, {"erro": str(e), "detalhe": traceback.format_exc()})

            def _arquivo(self, nome):
                base = pasta_web().resolve()
                p = (base / nome).resolve()
                if base not in p.parents and p != base or not p.is_file():
                    return self._envia(404, {"erro": "não encontrado"})
                tipo = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                if tipo.startswith("text/") or tipo in ("application/javascript",):
                    tipo += "; charset=utf-8"
                return self._envia(200, p.read_bytes(), tipo)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", porta), H)
        self.httpd.daemon_threads = True
        self.porta = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.porta}/"

    def iniciar(self):
        t = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        t.start()
        return t

    def parar(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    # ══════════════════ leitura ══════════════════
    def get(self, rota, q):
        p = self.projeto
        if rota == "/api/estado":
            return p.resumo()
        if rota == "/api/vista":
            return p.info_vista(q["id"])
        if rota == "/api/base.png":
            return p.base_png(q["id"])
        if rota == "/api/calor.png":
            return p.calor_png(q["id"], q.get("chave"), q.get("linha", "1") != "0")
        if rota == "/api/valor":
            return p.valor_em(q["id"], float(q["x"]), float(q["y"])) or {}
        if rota == "/api/medicoes":
            return p.medicoes_na_vista(q["id"])
        return None

    # ══════════════════ ações ══════════════════
    def post(self, rota, d):
        p = self.projeto
        if rota == "/api/arquivos/escolher":
            if not self.dialogos:
                return {"caminhos": [], "conta": {}}
            caminhos = escolher("arquivos", "Arquivos da cobertura")
            conta = p.adicionar(caminhos) if caminhos else {}
            return {"caminhos": caminhos, "conta": conta}
        if rota == "/api/arquivos/adicionar":
            return {"conta": p.adicionar(d.get("caminhos") or [])}
        if rota == "/api/arquivos/remover":
            p.remover_arquivo(d.get("caminho"))
            return {"ok": True}
        if rota == "/api/calcular":
            return {"iniciado": p.iniciar(p.abrir)}
        if rota == "/api/compor":
            return p.compor(d["id"], d["banda"], d.get("nomes") or [])
        if rota == "/api/tx":
            return {"mudou": p.atualizar_tx(d["nome"], d.get("campos") or {})}
        if rota == "/api/tx/nova":
            v = p.vista(d["id"])
            lat, lon = v.latlon_de(float(d["x"]), float(d["y"]))
            return {"nome": p.nova_proposta(lat, lon, d.get("base"))}
        if rota == "/api/tx/remover":
            return {"ok": p.remover_tx(d["nome"])}
        if rota == "/api/prm":
            return {"refazer": p.atualizar_prm(d.get("campos") or {})}
        if rota == "/api/planilha/salvar":
            caminho = d.get("caminho")
            if d.get("como") and self.dialogos:
                esc = escolher("salvar", "Salvar planilha das ERB/ERM")
                if not esc:
                    return {"cancelado": True}
                caminho = esc[0]
            return {"caminho": p.salvar_planilha(caminho)}
        if rota == "/api/exportar":
            pasta = d.get("pasta")
            if not pasta and self.dialogos:
                esc = escolher("pasta", "Pasta para exportar")
                if not esc:
                    return {"cancelado": True}
                pasta = esc[0]
            if not pasta:
                return {"cancelado": True}
            if d.get("tipo") == "relatorio":
                def _rel():
                    p._fase("exportando", "Relatório")
                    fs = p.exportar_relatorio(pasta, d.get("nome"))
                    p.ultima_exportacao = {"pasta": pasta, "arquivos": fs}
                    p._fase("pronto", f"Relatório: {len(fs)} arquivos")
                return {"iniciado": p.iniciar(_rel), "pasta": pasta}
            return {"arquivos": p.exportar_vista(d["id"], pasta), "pasta": pasta}
        if rota == "/api/abrir":
            return {"ok": abrir_no_sistema(d.get("caminho"))}
        if rota == "/api/sair":
            threading.Thread(target=lambda: (time.sleep(0.2), os._exit(0)), daemon=True).start()
            return {"ok": True}
        return None


def _json(o):
    import numpy as np
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, Path):
        return str(o)
    return str(o)
