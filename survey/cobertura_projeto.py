#!/usr/bin/env python3
"""
Cobertura Estimada — o projeto aberto no programa.

Guarda os arquivos (imagem e terreno de cada área, a planilha das ERB/ERM,
as medições do survey), as ERB/ERM com tudo o que se pode mexer nelas e o
cálculo de cada uma. A janela só pede e mostra; tudo o que calcula mora
aqui e é testável sem tela.

O que deixa o programa ágil é separar o que é caro do que é barato:

  caro    o perfil do relevo de cada ERB/ERM: espaço livre + difração e a
          elevação até cada ponto (~0,5 s cada, várias ao mesmo tempo, e
          guardado em disco). Só se refaz se mudar a posição, a altura ou
          um parâmetro do terreno.
  médio   levar isso para os pixels de uma vista, com o diagrama vertical
          e o setor (~0,1 s por ERB/ERM, guardado na memória).
  barato  potência, ganho, cabo e a correção da calibração: uma soma.
"""
import math, threading, json, hashlib, csv, io, time, traceback
from collections import OrderedDict
from pathlib import Path

import numpy as np

import motor_survey as rm
import cobertura_estimada as ce

BANDAS = list(ce.FREQ_MHZ)                 # ["2.4 GHz", "5.8 GHz"]
MAX_PX_VISTA = 1800                        # lado maior da imagem de uma vista
CACHE_PX_BYTES = 700 * 1024 * 1024         # teto das grades guardadas na memória

# O que muda o perfil do relevo. Mexer em qualquer um refaz o cálculo das
# ERB/ERM; o resto (potência, ganho, diagrama) não.
PRM_GEOMETRIA = ("raio_m", "altura_rx_m", "k", "raio_livre_mastro_m")
# Altura da antena quando a planilha não diz: o rádio da ERM fica a 6 m e
# o da ERB a 8 m.
ALTURA_PADRAO = {"ERB": 8.0, "ERM": 6.0}
# O que a janela deixa ajustar de forma global.
PRM_EDITAVEIS = {
    "altura_rx_m": (0.5, 30.0), "ganho_rx_dbi": (-10.0, 20.0),
    "requisito_dbm": (-110.0, -40.0), "raio_m": (300.0, 15000.0),
    "k": (0.5, 4.0), "raio_livre_mastro_m": (0.0, 50.0),
    "atenuacao_vertical_max_db": (3.0, 40.0),
}

# ── a perda e a elevação guardadas em 1 byte por ponto ──
# Perda: 40 a 166,5 dB em passos de 0,5 dB (255 = sem terreno). Abaixo de
# 40 dB não existe (o espaço livre a 3 m já passa de 49 dB) e acima de
# 166,5 o sinal está muito abaixo do que o mapa pinta.
_P0, _PP = 40.0, 0.5
_TAB_PERDA = np.arange(256, dtype="float32") * _PP + _P0
_TAB_PERDA[255] = np.nan
# Elevação: ±63,5° em passos de 0,5° (-128 = sem terreno). Além de 63° o
# diagrama vertical já está no máximo.
_EP = 0.5
_TAB_ELEV = (np.arange(256, dtype="float32") - 128) * _EP
_TAB_ELEV[0] = np.nan                     # índice 0 = valor −128


def _q_perda(p):
    q = np.clip(np.round((p - _P0) / _PP), 0, 254)
    return np.where(np.isfinite(p), q, 255).astype(np.uint8)


def _q_elev(e):
    q = np.clip(np.round(e / _EP), -127, 127)
    return (np.where(np.isfinite(e), q, -128).astype(np.int16) + 128).astype(np.uint8)


def tipo_de(nome):
    n = (nome or "").strip().upper()
    return "ERB" if n.startswith("ERB") else ("ERM" if n.startswith("ERM") else "—")


def _sem_acento(txt):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", str(txt or ""))
                   if not unicodedata.combining(c))


def _f(v, padrao=None):
    try:
        return padrao if v is None or v == "" else float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return padrao


class Calculo:
    """O perfil de uma ERB/ERM, em polar em volta dela."""
    __slots__ = ("xy", "h_tx", "n_rad", "K", "cel", "perda", "elev", "chave")

    def __init__(self, xy, h_tx, n_rad, K, cel, perda, elev, chave):
        self.xy, self.h_tx, self.n_rad, self.K, self.cel = xy, h_tx, n_rad, K, cel
        self.perda, self.elev, self.chave = perda, elev, chave

    def indices(self, xs, ys):
        """(raio, passo, distância, ângulo) de cada ponto."""
        dx, dy = np.asarray(xs) - self.xy[0], np.asarray(ys) - self.xy[1]
        d = np.hypot(dx, dy)
        a = np.mod(np.arctan2(dy, dx), 2 * math.pi)
        ri = np.round(a / (2 * math.pi / self.n_rad)).astype(np.int32) % self.n_rad
        ki = np.clip(np.round(d / self.cel).astype(np.int32) - 1, 0, self.K - 1)
        return ri, ki, d, a

    def passos(self, d):
        """Os dois passos do raio em volta da distância `d` e o peso do
        segundo: o passo k está a (k+1)·célula da antena."""
        u = np.clip(np.asarray(d, dtype="float64") / self.cel - 1.0, 0.0, self.K - 1.0)
        k0 = np.floor(u).astype(np.int32)
        k1 = np.minimum(k0 + 1, self.K - 1)
        return k0, k1, (u - k0).astype("float32")


class Vista:
    """O que a tela mostra de uma área (ou de todas): a imagem de fundo,
    a grade com as coordenadas de cada pixel e as ERB/ERM que entram."""

    def __init__(self, vid, nome, area, fundo, grade, txs):
        self.id, self.nome, self.area = vid, nome, area
        self.fundo, self.grade, self.txs = fundo, grade, list(txs)
        self.base_png = None

    @property
    def forma(self):
        return self.grade.dentro.shape

    def px_de(self, lat, lon):
        from rasterio import warp
        xs, ys = warp.transform("EPSG:4326", self.fundo["crs"], [lon], [lat])
        c, l = ~self.fundo["transform"] * (xs[0], ys[0])
        return float(c), float(l)

    def latlon_de(self, x, y):
        from rasterio import warp
        X, Y = self.fundo["transform"] * (x, y)
        lon, lat = warp.transform(self.fundo["crs"], "EPSG:4326", [X], [Y])
        return float(lat[0]), float(lon[0])


class Projeto:
    def __init__(self, pasta_dados=None, cfg=None):
        self.cfg = cfg if cfg is not None else rm.carregar_config()
        self.prm = ce.parametros(self.cfg)
        self.pasta = Path(pasta_dados or ".").resolve()
        self.cache_dir = self.pasta / "cobertura_cache"
        self.lock = threading.RLock()
        self.arquivos = []                 # áreas: tif, las/laz, kmz/kml
        self.planilha = None               # infraestrutura.csv
        self.arq_medicoes = []             # capturas do MeshMapper
        self.areas, self.mos = [], None
        self.txs = OrderedDict()           # nome → ERB/ERM editável
        self.calc = {}                     # nome → Calculo
        self.vistas = {}                   # id → Vista
        self.medicoes = []                 # (nome, banda, x, y, rssi, lat, lon)
        self.cal = None
        self.usar_calibracao = True
        self._px = OrderedDict()
        self._px_bytes = 0
        self._comp = {}                    # vista → última composição
        self._assinatura_terreno = ""
        self.rev = 0
        self.estado = {"fase": "vazio", "feito": 0, "total": 0, "mensagem": ""}
        self.avisos = []
        self.ultima_exportacao = None
        self._job = None
        self._ler_config()

    # ══════════════════ configuração guardada ══════════════════
    def _ler_config(self):
        c = self.cfg
        if not c.has_section("cobertura"):
            return
        arqs = [x.strip() for x in c.get("cobertura", "arquivos", fallback="").split(";") if x.strip()]
        med = [x.strip() for x in c.get("cobertura", "medicoes", fallback="").split(";") if x.strip()]
        self.arquivos = [a for a in arqs if Path(a).exists()]
        self.arq_medicoes = [a for a in med if Path(a).exists()]
        pl = c.get("cobertura", "infraestrutura", fallback="").strip()
        if pl and Path(pl).exists():
            self.planilha = str(Path(pl).resolve())

    def salvar_config(self):
        c = self.cfg
        if not c.has_section("cobertura"):
            c.add_section("cobertura")
        c.set("cobertura", "arquivos", ";".join(self.arquivos))
        c.set("cobertura", "medicoes", ";".join(self.arq_medicoes))
        if self.planilha:
            c.set("cobertura", "infraestrutura", self.planilha)
        for k in PRM_EDITAVEIS:
            # repr, não :g — o k = 4/3 virava 1,33333 e a chave do cache em
            # disco mudava: reabrir recalculava tudo.
            c.set("cobertura", k, repr(float(self.prm[k])))
        try:
            with open(self.pasta / rm.CONFIG_FILE, "w", encoding="utf-8") as fh:
                c.write(fh)
        except Exception as e:
            self.avisos.append(f"config.ini não gravado: {e}")

    # ══════════════════ arquivos ══════════════════
    @staticmethod
    def classificar(caminho):
        """"area", "planilha", "medicao" ou None, pelo conteúdo quando a
        extensão não basta (KMZ de área × KMZ do MeshMapper; CSV da
        planilha × CSV do MeshMapper)."""
        p = Path(caminho)
        ext = p.suffix.lower()
        if ext in (".tif", ".tiff", ".las", ".laz", ".kml"):
            return "area"
        if ext == ".json":
            return "medicao"
        if ext == ".kmz":
            import zipfile
            try:
                with zipfile.ZipFile(p) as z:
                    if any(n.endswith("data.json") for n in z.namelist()):
                        return "medicao"
            except Exception:
                pass
            return "area"
        if ext == ".csv":
            try:
                txt, _ = ce._texto_da_planilha(p)
                cab = txt.splitlines()[0].lower() if txt else ""
            except Exception:
                cab = ""
            sep = ";" if cab.count(";") >= cab.count(",") else ","
            cols = {c.strip() for c in cab.split(sep)}
            return "planilha" if "nome" in cols and ({"lat", "altura_m"} & cols) else "medicao"
        return None

    def adicionar(self, caminhos):
        """Separa o que chegou e devolve {"area": n, "planilha": n, ...}."""
        conta = {"area": 0, "planilha": 0, "medicao": 0, "ignorado": 0}
        with self.lock:
            for c in caminhos:
                c = str(Path(c).resolve())
                t = self.classificar(c)
                if t == "area" and c not in self.arquivos:
                    self.arquivos.append(c)
                elif t == "planilha":
                    self.planilha = c
                elif t == "medicao" and c not in self.arq_medicoes:
                    self.arq_medicoes.append(c)
                elif t is None:
                    conta["ignorado"] += 1
                    continue
                conta[t] += 1
        return conta

    def remover_arquivo(self, caminho):
        with self.lock:
            for lst in (self.arquivos, self.arq_medicoes):
                if caminho in lst:
                    lst.remove(caminho)
            if self.planilha == caminho:
                self.planilha = None

    # ══════════════════ abrir e calcular ══════════════════
    def iniciar(self, fn, *a):
        """Roda `fn` numa linha à parte; a tela acompanha por `estado`."""
        with self.lock:
            if self._job is not None and self._job.is_alive():
                return False
            self._job = threading.Thread(target=self._rodar, args=(fn,) + a, daemon=True)
            self._job.start()
            return True

    def ocupado(self):
        return self._job is not None and self._job.is_alive()

    def _rodar(self, fn, *a):
        try:
            fn(*a)
        except Exception as e:
            self.estado = {"fase": "erro", "feito": 0, "total": 0,
                           "mensagem": f"{e}", "detalhe": traceback.format_exc()}

    def _fase(self, fase, mensagem="", feito=0, total=0):
        self.estado = {"fase": fase, "feito": feito, "total": total, "mensagem": mensagem}

    def abrir(self):
        """Lê áreas, terreno, planilha e medições, e calcula todas as
        ERB/ERM. Bloqueia; a tela usa `iniciar(projeto.abrir)`."""
        self.avisos = []
        self._fase("carregando", "Lendo as áreas")
        areas = rm.carregar_areas(list(self.arquivos), self.cfg,
                                  aviso=lambda t: self.avisos.append(str(t).strip())) or []
        caminhos = [a["terreno"] for a in areas if a.get("terreno")]
        if not caminhos:
            raise RuntimeError("Nenhum terreno (LAS/LAZ) entre os arquivos.")
        self._fase("carregando", "Lendo o terreno")
        mos = ce.mosaico(caminhos, self.prm["celula_m"],
                         crs_de={a["terreno"]: a.get("crs_terreno") for a in areas
                                 if a.get("terreno")})
        assin = []
        for c in mos.get("caminhos") or caminhos:
            try:
                s = Path(c).stat(); assin.append((str(Path(c).resolve()), s.st_size, int(s.st_mtime)))
            except OSError:
                assin.append((str(c), 0, 0))
        with self.lock:
            self.areas, self.mos = areas, mos
            self._assinatura_terreno = json.dumps([assin, list(tuple(mos["transform"])[:6]),
                                                   list(mos["z"].shape)])
            self.vistas, self._comp = {}, {}
            self._px.clear(); self._px_bytes = 0
        self._fase("carregando", "Lendo as ERB/ERM")
        self.carregar_planilha()
        self._fase("carregando", "Lendo as medições")
        self.carregar_medicoes()
        self.calcular_todas()
        self.salvar_config()

    def carregar_planilha(self):
        txs = OrderedDict()
        if self.planilha and Path(self.planilha).exists():
            linhas = ce.ler_infraestrutura(self.planilha)
            for t in ce.transmissores(None, linhas, self.prm):
                e = self._editavel(t)
                txs[e["nome"]] = e
        with self.lock:
            # Propostas criadas na tela e ainda não salvas ficam.
            for n, t in self.txs.items():
                if t.get("proposta") and n not in txs:
                    txs[n] = t
            self.txs = txs
            self.rev += 1

    def _editavel(self, t):
        prm = self.prm
        ativas = set(t.get("bandas") or BANDAS)
        wl = {}
        for b in BANDAS:
            ab = ce._da_banda(t, "abertura_v_banda", "abertura_vertical", b,
                              prm.get("abertura_vertical_graus") or None)
            wl[b] = {"ativa": b in ativas,
                     "potencia_dbm": float((t.get("potencia") or {}).get(b, prm["potencia_dbm"])),
                     "ganho_dbi": float(ce._da_banda(t, "ganho_banda", "ganho_dbi", b,
                                                     prm["ganho_tx_dbi"])),
                     "abertura_vertical": float(ab) if ab else 0.0}
        return {"nome": t["nome"].strip(), "tipo": tipo_de(t["nome"]),
                "lat": t.get("lat"), "lon": t.get("lon"), "alt_gps": t.get("alt"),
                "altura_m": float(t["altura_m"] if t.get("altura_m") is not None
                                  else ALTURA_PADRAO.get(tipo_de(t["nome"]), prm["altura_tx_m"])),
                "perda_cabo_db": float(t["perda_cabo_db"] if t.get("perda_cabo_db") is not None
                                       else prm["perda_cabo_db"]),
                "azimute": t.get("azimute"), "abertura": t.get("abertura"),
                "inclinacao": float(t["inclinacao"] if t.get("inclinacao") is not None
                                    else prm.get("inclinacao_graus", 0.0)),
                "proposta": bool(t.get("proposta")), "ativa": t.get("ativa", True) is not False,
                "wlan": wl}

    def carregar_medicoes(self):
        med = []
        if self.mos is not None:
            for c in self.arq_medicoes:
                try:
                    _sv, am, pr = rm.ler_meshmapper(c)
                    med += ce.medidas_do_survey(am, pr, self.mos["crs"])
                except Exception as e:
                    self.avisos.append(f"{Path(c).name}: {e}")
        with self.lock:
            self.medicoes = med

    def _chave_geo(self, tx):
        p = {k: round(float(self.prm[k]), 6) for k in PRM_GEOMETRIA}
        p["celula_m"] = round(float(self.prm["celula_m"]), 6)
        bruto = json.dumps([self._assinatura_terreno, p,
                            round(tx["lat"], 7), round(tx["lon"], 7),
                            round(tx["altura_m"], 3), tx.get("alt_gps"), 5], sort_keys=True)
        return hashlib.sha1(bruto.encode()).hexdigest()

    def _calcular_tx(self, nome, usar_disco=True):
        """O perfil de uma ERB/ERM: do disco, se já foi feito com os mesmos
        dados; senão, calculado e guardado. None sem posição."""
        tx = self.txs.get(nome)
        if tx is None or self.mos is None or tx.get("lat") is None or tx.get("lon") is None:
            return None
        chave = self._chave_geo(tx)
        antigo = self.calc.get(nome)
        if antigo is not None and antigo.chave == chave:
            return antigo
        arq = self.cache_dir / f"{chave}.npz"
        if usar_disco and arq.exists():
            try:
                z = np.load(arq, allow_pickle=False)
                m = json.loads(str(z["meta"]))
                perda = {b: z[f"p{i}"] for i, b in enumerate(BANDAS) if f"p{i}" in z.files}
                return Calculo(tuple(m["xy"]), m["h_tx"], m["n_rad"], m["K"], m["cel"],
                               perda, z["elev"], chave)
            except Exception:
                pass
        t_ce = {"lat": tx["lat"], "lon": tx["lon"], "altura_m": tx["altura_m"],
                "alt": tx.get("alt_gps")}
        pos = ce.posicao_da_antena(self.mos, t_ce, self.prm)
        if isinstance(pos, str):
            self.avisos.append(f"{nome}: {pos}")
            return None
        xy, h_tx, _alt = pos
        geo = ce._geometria(self.mos, xy, h_tx, self.prm)
        perda = {b: _q_perda(ce.perda_caminho_db(geo, ce.FREQ_MHZ[b])) for b in BANDAS}
        elev = _q_elev(ce.elevacao_graus(geo))
        c = Calculo(tuple(map(float, xy)), float(h_tx), geo["n_rad"], geo["K"],
                    float(geo["cel"]), perda, elev, chave)
        del geo
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            meta = json.dumps({"xy": list(c.xy), "h_tx": c.h_tx, "n_rad": c.n_rad,
                               "K": c.K, "cel": c.cel})
            np.savez(arq, meta=np.array(meta), elev=elev,
                     **{f"p{i}": perda[b] for i, b in enumerate(BANDAS)})
        except Exception:
            pass
        return c

    def calcular_todas(self, nomes=None):
        """Calcula (ou lê do disco) as ERB/ERM, várias ao mesmo tempo."""
        from concurrent.futures import ThreadPoolExecutor
        nomes = [n for n in (nomes or list(self.txs))
                 if self.txs[n].get("lat") is not None and self.txs[n].get("lon") is not None]
        total = len(nomes)
        self._fase("calculando", "", 0, total)
        feitos = 0
        with ThreadPoolExecutor(ce.linhas_de_calculo(total)) as ex:
            for nome, c in zip(nomes, ex.map(self._calcular_tx, nomes)):
                with self.lock:
                    if c is not None:
                        self.calc[nome] = c
                    else:
                        self.calc.pop(nome, None)
                    self._descartar_px(nome)
                feitos += 1
                self._fase("calculando", nome, feitos, total)
        with self.lock:
            for n in list(self.calc):
                if n not in self.txs:
                    del self.calc[n]
            for v in self.vistas.values():
                v.txs = self._txs_da_area(v.area if v.id != "todas" else None)
            self._calibrar()
            self.rev += 1
        self._fase("pronto", f"{len(self.calc)} ERB/ERM calculadas")

    # ══════════════════ vistas ══════════════════
    def lista_vistas(self):
        out = [{"id": "todas", "nome": "Todas as áreas"}] if self.areas else []
        out += [{"id": f"a{i}", "nome": a["nome"]} for i, a in enumerate(self.areas)]
        return out

    def _txs_da_area(self, area):
        """As ERB/ERM de uma área são as que estão DENTRO dela; na vista
        de todas as áreas, todas."""
        nomes = [n for n in self.txs if n in self.calc]
        if area is None:
            return nomes
        return [n for n in nomes if rm._na_area(area, self.txs[n]["lat"], self.txs[n]["lon"])]

    def vista(self, vid):
        with self.lock:
            v = self.vistas.get(vid)
            if v is not None:
                return v
            if self.mos is None:
                raise RuntimeError("Nada calculado ainda.")
            if vid == "todas":
                area = {"nome": "Todas as áreas",
                        "poligonos": [g for a in self.areas for g in a["poligonos"]]}
                fundo = ce.fundo_do_conjunto(self.areas, self.mos, MAX_PX_VISTA)
                txs = self._txs_da_area(None)
            else:
                area = self.areas[int(vid[1:])]
                fundo = None
                if area.get("imagem"):
                    try:
                        fundo = rm.fundo_da_area(area, max_px=MAX_PX_VISTA)
                    except Exception as e:
                        self.avisos.append(f"imagem de {area['nome']}: {e}")
                fundo = fundo or ce.fundo_do_terreno(area, self.mos, max_px=MAX_PX_VISTA)
                txs = self._txs_da_area(area)
            if fundo is None:
                raise RuntimeError(f"{area['nome']}: sem imagem e sem terreno")
            v = Vista(vid, area["nome"], area, fundo, ce.GradeDaArea(area, fundo, self.mos), txs)
            self.vistas[vid] = v
            return v

    def base_png(self, vid):
        v = self.vista(vid)
        if v.base_png is None:
            from PIL import Image
            f = v.fundo
            rgba = np.dstack([f["rgb"], np.where(f["valido"], 255, 0).astype("uint8")])
            im = Image.fromarray(rgba, "RGBA")
            for a in (self.areas if vid == "todas" else [v.area]):
                rm._desenhar_contorno(im, a, f)
            buf = io.BytesIO(); im.save(buf, "PNG", compress_level=1)
            v.base_png = buf.getvalue()
        return v.base_png

    def info_vista(self, vid):
        v = self.vista(vid)
        h, w = v.forma
        txs = []
        for n in self.txs:
            t = self.txs[n]
            if t.get("lat") is None:
                continue
            x, y = v.px_de(t["lat"], t["lon"])
            if -0.05 * w <= x <= 1.05 * w and -0.05 * h <= y <= 1.05 * h:
                txs.append({"nome": n, "x": x, "y": y, "tipo": t["tipo"],
                            "proposta": t["proposta"], "ativa": t["ativa"],
                            "na_vista": n in v.txs, "calculada": n in self.calc})
        rot = []
        if vid == "todas":
            for i, a in enumerate(self.areas):
                lat = [q[0] for g in a["poligonos"] for q in g["externo"]]
                lon = [q[1] for g in a["poligonos"] for q in g["externo"]]
                x, y = v.px_de(sum(lat) / len(lat), sum(lon) / len(lon))
                rot.append({"id": f"a{i}", "nome": a["nome"], "x": x, "y": y})
        return {"id": vid, "nome": v.nome, "largura": w, "altura": h,
                "m_px": float(v.grade.m_px), "txs": txs, "nomes": list(v.txs),
                "areas": rot, "imagem": v.fundo.get("arquivo")}

    # ══════════════════ sinal na vista ══════════════════
    def base_db(self, nome, banda):
        """Potência + ganho da antena da ERB/ERM + ganho do veículo − cabo."""
        t = self.txs[nome]; wl = t["wlan"][banda]
        return wl["potencia_dbm"] + wl["ganho_dbi"] + self.prm["ganho_rx_dbi"] - t["perda_cabo_db"]

    def correcao(self, banda):
        if not self.usar_calibracao or not self.cal or banda not in self.cal:
            return 0.0
        return float(self.cal[banda].get("correcao") or 0.0)

    def _params_antena(self, nome, banda):
        t = self.txs[nome]
        ab_v = t["wlan"][banda]["abertura_vertical"] or 0.0
        setor = ((float(t["azimute"]), float(t["abertura"]))
                 if t.get("azimute") is not None and t.get("abertura") else None)
        return ab_v, float(t.get("inclinacao") or 0.0), setor

    def _perda_nos_pontos(self, c, banda, xs, ys, ab_v, incl, setor):
        """Perda total (caminho + diagrama vertical + setor) em pontos.
        Ao longo do raio, interpolada entre os dois passos vizinhos: o
        veículo raramente está exatamente a (k+1)·célula da antena, e o
        passo mais próximo errava até meia célula de posição."""
        ri, _ki, d, a = c.indices(xs, ys)
        k0, k1, w = c.passos(d)
        tab = c.perda[banda]
        p0, p1 = _TAB_PERDA[tab[ri, k0]], _TAB_PERDA[tab[ri, k1]]
        if ab_v:
            mx = self.prm["atenuacao_vertical_max_db"]
            p0 = p0 + ce.perda_vertical_db(_TAB_ELEV[c.elev[ri, k0]], ab_v, incl, mx)
            p1 = p1 + ce.perda_vertical_db(_TAB_ELEV[c.elev[ri, k1]], ab_v, incl, mx)
        # Um dos dois sem terreno: vale o outro.
        p0 = np.where(np.isfinite(p0), p0, p1)
        p1 = np.where(np.isfinite(p1), p1, p0)
        perda = p0 + (p1 - p0) * w
        perda = np.where(d <= c.K * c.cel, perda, np.nan)
        if setor:
            rumo = (90.0 - np.degrees(a)) % 360.0
            perda = perda + ce.perda_setor_db(rumo, setor[0], setor[1])
        return perda.astype("float32")

    def _descartar_px(self, nome=None):
        for k in [k for k in self._px if nome is None or k[1] == nome]:
            arr = self._px.pop(k)
            if arr is not None:
                self._px_bytes -= arr[2].nbytes

    def _perda_px(self, v, nome, banda):
        """A perda de uma ERB/ERM em cada pixel da vista, suavizada na
        escala da célula do terreno, só no quadrado do raio de cálculo:
        (linha0, coluna0, float16) ou None."""
        from scipy.ndimage import gaussian_filter
        c = self.calc.get(nome)
        t = self.txs.get(nome)
        if c is None or t is None or not t["ativa"] or not t["wlan"][banda]["ativa"]:
            return None
        ab_v, incl, setor = self._params_antena(nome, banda)
        chave = (v.id, nome, banda, c.chave, ab_v, incl, setor,
                 self.prm["atenuacao_vertical_max_db"])
        with self.lock:
            if chave in self._px:
                self._px.move_to_end(chave)
                return self._px[chave]
        X, Y = v.grade.X, v.grade.Y
        R = c.K * c.cel
        perto = (np.abs(X - c.xy[0]) <= R) & (np.abs(Y - c.xy[1]) <= R)
        linhas = np.flatnonzero(perto.any(axis=1))
        cols = np.flatnonzero(perto.any(axis=0))
        res = None
        if linhas.size and cols.size:
            l0, l1, c0, c1 = linhas[0], linhas[-1] + 1, cols[0], cols[-1] + 1
            p = self._perda_nos_pontos(c, banda, X[l0:l1, c0:c1], Y[l0:l1, c0:c1],
                                       ab_v, incl, setor)
            sig = max(0.5, 0.6 * c.cel / max(v.grade.m_px, 1e-6))
            fin = np.isfinite(p)
            if fin.any():
                num = gaussian_filter(np.where(fin, p, 0.0).astype("float32"), sig)
                den = gaussian_filter(fin.astype("float32"), sig)
                p = np.where(fin, num / np.maximum(den, 1e-3), np.nan)
            res = (int(l0), int(c0), p.astype("float16"))
        with self.lock:
            self._px[chave] = res
            if res is not None:
                self._px_bytes += res[2].nbytes
            while self._px_bytes > CACHE_PX_BYTES and len(self._px) > 1:
                _k, velho = self._px.popitem(last=False)
                if velho is not None:
                    self._px_bytes -= velho[2].nbytes
        return res

    def nomes_validos(self, vid, banda, nomes):
        v = self.vista(vid)
        dentro = set(v.txs)
        return [n for n in nomes if n in dentro and n in self.calc and self.txs[n]["ativa"]
                and self.txs[n]["wlan"][banda]["ativa"]]

    def compor(self, vid, banda, nomes):
        """O sinal mais forte entre as ERB/ERM escolhidas em cada pixel da
        vista, quem é ele e as contas da área."""
        from concurrent.futures import ThreadPoolExecutor
        v = self.vista(vid)
        nomes = self.nomes_validos(vid, banda, nomes)
        h, w = v.forma
        val = np.full((h, w), np.nan, dtype="float32")
        idx = np.full((h, w), -1, dtype="int16")
        with ThreadPoolExecutor(ce.linhas_de_calculo(len(nomes))) as ex:
            grades = list(ex.map(lambda n: self._perda_px(v, n, banda), nomes))
        corr = self.correcao(banda)
        for k, (n, g) in enumerate(zip(nomes, grades)):
            if g is None:
                continue
            l0, c0, arr = g
            rssi = (self.base_db(n, banda) + corr) - arr.astype("float32")
            jan = val[l0:l0 + arr.shape[0], c0:c0 + arr.shape[1]]
            jdx = idx[l0:l0 + arr.shape[0], c0:c0 + arr.shape[1]]
            melhor = np.isfinite(rssi) & ~(jan >= rssi)
            jan[melhor] = rssi[melhor]
            jdx[melhor] = k
        req = float(self.prm["requisito_dbm"])
        est = self._estatisticas(v, val, idx, nomes, req)
        with self.lock:
            self.rev += 1
            chave = f"{vid}-{self.rev}"
            self._comp[vid] = {"chave": chave, "banda": banda, "nomes": nomes,
                               "val": val, "idx": idx, "estat": est, "png": None}
        return {"chave": chave, "nomes": nomes, "estat": est, "banda": banda,
                "correcao_db": corr}

    def _estatisticas(self, v, val, idx, nomes, req):
        dentro = v.grade.dentro
        n_area = int(dentro.sum())
        m2 = float(v.grade.m_px) ** 2
        fin = dentro & np.isfinite(val)
        acima = fin & (val > req)
        vv = val[fin]
        por_tx = {}
        if nomes and acima.any():
            cont = np.bincount(idx[acima].astype(np.int64), minlength=len(nomes))
            por_tx = {n: round(100.0 * int(cont[k]) / n_area, 1)
                      for k, n in enumerate(nomes) if cont[k]}
        return {"pct_acima": round(100.0 * int(acima.sum()) / n_area, 1) if n_area else None,
                "km2_acima": round(int(acima.sum()) * m2 / 1e6, 3),
                "km2_area": round(n_area * m2 / 1e6, 3),
                "mediana_dbm": round(float(np.median(vv)), 1) if vv.size else None,
                "p10_dbm": round(float(np.percentile(vv, 10)), 1) if vv.size else None,
                "pct_sem_sinal": round(100.0 * (n_area - int(fin.sum())) / n_area, 1) if n_area else None,
                "n_tx": len(nomes), "requisito_dbm": req, "melhor_servidor_pct": por_tx}

    def calor_png(self, vid, chave=None, linha=True):
        comp = self._comp.get(vid)
        if comp is None or (chave and comp["chave"] != chave):
            return None
        if comp["png"] is None or comp.get("linha") != linha:
            from PIL import Image
            v = self.vista(vid)
            cam = ce.camada_de_calor(v.grade, comp["val"], float(self.prm["requisito_dbm"]),
                                     alfa_max=1.0, linha=linha)
            buf = io.BytesIO(); Image.fromarray(cam, "RGBA").save(buf, "PNG", compress_level=1)
            comp["png"], comp["linha"] = buf.getvalue(), linha
        return comp["png"]

    def valor_em(self, vid, x, y):
        """O que há no pixel (x, y) da vista: o sinal, quem serve, as três
        mais fortes, a cota e a posição."""
        comp = self._comp.get(vid)
        v = self.vista(vid)
        h, w = v.forma
        xi, yi = int(x), int(y)
        if comp is None or not (0 <= xi < w and 0 <= yi < h):
            return None
        lat, lon = v.latlon_de(xi + 0.5, yi + 0.5)
        X, Y = float(v.grade.X[yi, xi]), float(v.grade.Y[yi, xi])
        z = ce._z_no_ponto(self.mos, X, Y)
        out = {"lat": round(lat, 6), "lon": round(lon, 6),
               "cota_m": None if z is None else round(z, 1),
               "dentro": bool(v.grade.dentro[yi, xi]), "dbm": None, "servidor": None,
               "fortes": []}
        val = float(comp["val"][yi, xi])
        if math.isfinite(val):
            out["dbm"] = round(val, 1)
            k = int(comp["idx"][yi, xi])
            if k >= 0:
                out["servidor"] = comp["nomes"][k]
        corr = self.correcao(comp["banda"])
        fortes = []
        for n in comp["nomes"]:
            g = self._perda_px(v, n, comp["banda"])
            if g is None:
                continue
            l0, c0, arr = g
            if l0 <= yi < l0 + arr.shape[0] and c0 <= xi < c0 + arr.shape[1]:
                p = float(arr[yi - l0, xi - c0])
                if math.isfinite(p):
                    c = self.calc[n]
                    fortes.append({"nome": n, "dbm": round(self.base_db(n, comp["banda"]) + corr - p, 1),
                                   "dist_m": round(math.hypot(X - c.xy[0], Y - c.xy[1]))})
        out["fortes"] = sorted(fortes, key=lambda f: -f["dbm"])[:3]
        return out

    # ══════════════════ mexer nas ERB/ERM ══════════════════
    _CAMPOS_TX = {"lat", "lon", "altura_m", "perda_cabo_db", "azimute", "abertura",
                  "inclinacao", "ativa"}
    _CAMPOS_WLAN = {"ativa", "potencia_dbm", "ganho_dbi", "abertura_vertical"}

    def atualizar_tx(self, nome, campos):
        """Muda o que veio em `campos` (e "wlan": {banda: {...}}). Devolve
        o que precisou refazer: "perfil" (posição/altura), "diagrama" ou
        "soma" (potência, ganho, cabo)."""
        with self.lock:
            t = self.txs.get(nome)
            if t is None:
                raise KeyError(nome)
            geo_antes = (t.get("lat"), t.get("lon"), t["altura_m"])
            for k, val in campos.items():
                if k not in self._CAMPOS_TX:
                    continue
                if k == "ativa":
                    t[k] = bool(val)
                elif k in ("azimute", "abertura"):
                    t[k] = _f(val)
                else:
                    nv = _f(val)
                    if nv is not None:
                        t[k] = nv
            for b, wl in (campos.get("wlan") or {}).items():
                if b not in t["wlan"]:
                    continue
                for k, val in wl.items():
                    if k == "ativa":
                        t["wlan"][b][k] = bool(val)
                    elif k in self._CAMPOS_WLAN:
                        nv = _f(val)
                        if nv is not None:
                            t["wlan"][b][k] = nv
            mudou_geo = (t.get("lat"), t.get("lon"), t["altura_m"]) != geo_antes
            self.rev += 1
        if mudou_geo:
            c = self._calcular_tx(nome)
            with self.lock:
                if c is not None:
                    self.calc[nome] = c
                else:
                    self.calc.pop(nome, None)
                self._descartar_px(nome)
                for v in self.vistas.values():
                    v.txs = self._txs_da_area(v.area if v.id != "todas" else None)
                self._calibrar()
            return "perfil"
        if {"azimute", "abertura", "inclinacao"} & set(campos) or any(
                "abertura_vertical" in (wl or {}) for wl in (campos.get("wlan") or {}).values()):
            with self.lock:
                self._calibrar()
            return "diagrama"
        with self.lock:
            self._calibrar()
        return "soma"

    def _modelo_de_proposta(self):
        """A configuração mais comum entre as ERM da planilha (altura,
        cabo, inclinação e o WLAN de cada banda), sem setor: é o que uma
        ERM nova teria. Sem ERM, a de qualquer ERB/ERM; sem nenhuma, os
        padrões."""
        from collections import Counter
        reais = [t for t in self.txs.values() if not t.get("proposta")]
        for grupo in ([t for t in reais if t["tipo"] == "ERM"], reais):
            if grupo:
                chave = lambda t: json.dumps([t["altura_m"], t["perda_cabo_db"], t["inclinacao"],
                                              t["wlan"]], sort_keys=True)
                cont = Counter(chave(t) for t in grupo)
                alvo = cont.most_common(1)[0][0]
                t = json.loads(json.dumps(next(t for t in grupo if chave(t) == alvo)))
                t.update({"azimute": None, "abertura": None})
                return t
        return None

    def nova_proposta(self, lat, lon, base=None):
        """Uma ERB/ERM que ainda não existe, no ponto clicado. Copia os
        parâmetros de `base`; sem ela, os da ERM mais comum da planilha."""
        with self.lock:
            k = 1
            while f"PROPOSTA-{k:02d}" in self.txs:
                k += 1
            nome = f"PROPOSTA-{k:02d}"
            if base and base in self.txs:
                t = json.loads(json.dumps(self.txs[base]))
            else:
                t = self._modelo_de_proposta() or self._editavel({"nome": nome})
            t.update({"nome": nome, "tipo": "ERM", "lat": float(lat), "lon": float(lon),
                      "alt_gps": None, "proposta": True, "ativa": True})
            self.txs[nome] = t
        c = self._calcular_tx(nome)
        with self.lock:
            if c is not None:
                self.calc[nome] = c
            for v in self.vistas.values():
                v.txs = self._txs_da_area(v.area if v.id != "todas" else None)
            self.rev += 1
        return nome

    def remover_tx(self, nome):
        with self.lock:
            t = self.txs.get(nome)
            if t is None or not t.get("proposta"):
                return False
            del self.txs[nome]
            self.calc.pop(nome, None)
            self._descartar_px(nome)
            for v in self.vistas.values():
                v.txs = [n for n in v.txs if n != nome]
            self.rev += 1
            return True

    def atualizar_prm(self, campos):
        """Parâmetros globais. Os do terreno refazem todas as ERB/ERM (em
        segundo plano); os outros só a soma."""
        refazer = False
        with self.lock:
            for k, val in campos.items():
                if k == "usar_calibracao":
                    self.usar_calibracao = bool(val)
                    continue
                if k not in PRM_EDITAVEIS:
                    continue
                nv = _f(val)
                if nv is None:
                    continue
                lo, hi = PRM_EDITAVEIS[k]
                nv = min(hi, max(lo, nv))
                if self.prm[k] != nv:
                    self.prm[k] = nv
                    refazer |= k in PRM_GEOMETRIA
                    if k == "atenuacao_vertical_max_db":
                        self._descartar_px()
            self.rev += 1
        if refazer and self.mos is not None:
            with self.lock:
                self._descartar_px()
            self.iniciar(self.calcular_todas)
        else:
            with self.lock:
                self._calibrar()
        self.salvar_config()
        return refazer

    # ══════════════════ medições e calibração ══════════════════
    def _estimado_medicoes(self):
        """(nome, banda, medido, estimado) de cada medição, sem correção."""
        pares = []
        por = {}
        for m in self.medicoes:
            por.setdefault((ce._chave(m[0]), m[1]), []).append(m)
        chaves = {ce._chave(n): n for n in self.calc}
        for (k, b), ms in por.items():
            n = chaves.get(k)
            if n is None or b not in BANDAS:
                continue
            t = self.txs[n]
            if not t["ativa"] or not t["wlan"][b]["ativa"]:
                continue
            ab_v, incl, setor = self._params_antena(n, b)
            p = self._perda_nos_pontos(self.calc[n], b, [m[2] for m in ms], [m[3] for m in ms],
                                       ab_v, incl, setor)
            base = self.base_db(n, b)
            pares += [(n, b, float(m[4]), float(base - q)) for m, q in zip(ms, p) if math.isfinite(q)]
        return pares

    def _calibrar(self):
        if not self.medicoes or not self.calc:
            self.cal = None
            return
        pares = self._estimado_medicoes()
        self.cal = ce.calibrar(pares, BANDAS, self.prm["min_calibracao"],
                               self.prm["max_correcao_db"]) if pares else None

    def resumo_calibracao(self):
        if not self.cal:
            return None
        out = {}
        for b in BANDAS:
            c = self.cal.get(b) or {}
            out[b] = {"n": c.get("n", 0), "correcao_db": c.get("correcao"),
                      "rms_db": c.get("rms"), "calibrado": bool(c.get("calibrado")),
                      "rejeitada_db": c.get("rejeitada")}
        out["por_tx"] = [{"nome": n, "banda": b, "n": v["n"], "vies_db": v["vies"], "rms_db": v["rms"]}
                         for (n, b), v in sorted((self.cal.get("por_tx") or {}).items())]
        return out

    def medicoes_na_vista(self, vid, banda=None, nomes=None):
        """Os pontos medidos dentro da imagem, para as ERB/ERM e a banda
        da composição na tela: em cada posição do veículo, a ERB/ERM mais
        forte que ele ouviu, com o estimado DELA no mesmo ponto (com a
        correção). O erro é por par medido × estimado da mesma ERB/ERM —
        comparar com o mais forte de todas inflava o erro."""
        comp = self._comp.get(vid)
        v = self.vista(vid)
        h, w = v.forma
        if comp is not None:
            banda, nomes = comp["banda"], comp["nomes"]
        nomes = [n for n in (nomes or []) if n in self.calc]
        if not banda or not nomes:
            return {"pontos": [], "erro": {"n": 0, "vies_db": None, "rms_db": None}}
        por_chave = {ce._chave(n): n for n in nomes}
        cand = {}
        for m in self.medicoes:
            n = por_chave.get(ce._chave(m[0]))
            if n is None or m[1] != banda:
                continue
            x, y = v.px_de(m[5], m[6])
            if 0 <= x < w and 0 <= y < h:
                cand.setdefault(n, []).append((m, x, y))
        corr = self.correcao(banda)
        pos, erros = {}, []
        for n, lst in cand.items():
            ab_v, incl, setor = self._params_antena(n, banda)
            p = self._perda_nos_pontos(self.calc[n], banda, [m[2] for m, _x, _y in lst],
                                       [m[3] for m, _x, _y in lst], ab_v, incl, setor)
            base = self.base_db(n, banda) + corr
            for (m, x, y), q in zip(lst, p):
                est = float(base - q) if math.isfinite(q) else None
                if est is not None:
                    erros.append(est - m[4])
                k = (round(m[5], 6), round(m[6], 6))
                if k not in pos or m[4] > pos[k]["medido"]:
                    pos[k] = {"x": round(x, 1), "y": round(y, 1), "medido": round(m[4], 1),
                              "estimado": None if est is None else round(est, 1), "nome": n}
        e = np.array(erros)
        return {"pontos": list(pos.values()),
                "erro": {"n": int(e.size), "vies_db": round(float(e.mean()), 1) if e.size else None,
                         "rms_db": round(float(np.sqrt((e ** 2).mean())), 1) if e.size else None}}

    # ══════════════════ exportar ══════════════════
    def _txs_para_mapa(self):
        return [{"nome": n, "lat": t["lat"], "lon": t["lon"], "proposta": t["proposta"]}
                for n, t in self.txs.items() if t.get("lat") is not None and n in self.calc]

    def exportar_vista(self, vid, pasta):
        """O que está na tela: PNG para apresentar, GeoTIFF do mapa para o
        QGIS/ArcGIS e GeoTIFF em dBm."""
        comp = self._comp.get(vid)
        if comp is None:
            raise RuntimeError("Nada na tela para exportar.")
        v = self.vista(vid)
        pasta = Path(pasta); pasta.mkdir(parents=True, exist_ok=True)
        nome = (f"{rm._slug_arquivo(_sem_acento(v.nome))[:40]}_{comp['banda'].replace(' ', '').replace('.', '')}_"
                f"{time.strftime('%Y%m%d_%H%M')}")
        mapa = ce.mapa_de_calor(v.grade, comp["val"], self._txs_para_mapa(),
                                set(comp["nomes"]), float(self.prm["requisito_dbm"]))
        feitos = []
        arq = pasta / f"{nome}.png"
        arq.write_bytes(rm.png_do_mapa(mapa, v.fundo, max_px=2400)); feitos.append(arq)
        arq = pasta / f"{nome}_mapa.tif"
        rm.gravar_geotiff_do_mapa(arq, mapa, v.fundo); feitos.append(arq)
        arq = pasta / f"{nome}_dBm.tif"
        rio = rm._rasterio()
        with rio.open(arq, "w", driver="GTiff", width=v.forma[1], height=v.forma[0], count=1,
                      dtype="float32", crs=v.fundo["crs"], transform=v.fundo["transform"],
                      nodata=np.nan, compress="deflate", tiled=True) as d:
            d.write(np.where(v.grade.dentro, comp["val"], np.nan).astype("float32"), 1)
            d.set_band_description(1, f"RSSI estimado (dBm), {comp['banda']}")
        feitos.append(arq)
        return [str(f) for f in feitos]

    def contexto_relatorio(self):
        """O `ctx` que `cobertura_estimada.relatorio` espera, com o que está
        na tela agora (os parâmetros editados, não os da planilha)."""
        polares, usados = {}, []
        bandas = [b for b in BANDAS if any(t["ativa"] and t["wlan"][b]["ativa"] and n in self.calc
                                           for n, t in self.txs.items())]
        for n, t in self.txs.items():
            c = self.calc.get(n)
            if c is None or not t["ativa"]:
                continue
            info = {"xy": c.xy, "geo": {"n_rad": c.n_rad, "K": c.K, "cel": c.cel}}
            rumo = (90.0 - np.degrees(np.arange(c.n_rad) * (2 * math.pi / c.n_rad))) % 360.0
            ganho_u, ab_u = {}, {}
            for b in bandas:
                if not t["wlan"][b]["ativa"]:
                    continue
                ab_v, incl, setor = self._params_antena(n, b)
                perda = _TAB_PERDA[c.perda[b]]
                if ab_v:
                    perda = perda + ce.perda_vertical_db(_TAB_ELEV[c.elev], ab_v, incl,
                                                         self.prm["atenuacao_vertical_max_db"])
                    ab_u[b] = ab_v
                if setor:
                    perda = perda + ce.perda_setor_db(rumo, setor[0], setor[1])[:, None]
                info[b] = (self.base_db(n, b) - perda).astype("float16")
                ganho_u[b] = t["wlan"][b]["ganho_dbi"]
            polares[n] = info
            usados.append({"nome": n, "lat": t["lat"], "lon": t["lon"],
                           "altura_usada": t["altura_m"], "altura_padrao": False,
                           "potencia": {b: t["wlan"][b]["potencia_dbm"] for b in bandas
                                        if t["wlan"][b]["ativa"]},
                           "azimute": t.get("azimute"), "abertura": t.get("abertura"),
                           "ganho_usado": ganho_u, "abertura_v_usada": ab_u,
                           "inclinacao_usada": t.get("inclinacao") or 0.0,
                           "proposta": t["proposta"]})
        if self.usar_calibracao and self.cal:
            cal = self.cal
        else:
            cal = {b: {"correcao": 0.0, "n": 0, "calibrado": False, "rms": None} for b in bandas}
            cal["por_tx"] = {}
        return {"prm": dict(self.prm), "mos": self.mos, "bandas": bandas, "polares": polares,
                "pares": [], "usados": usados, "cal": cal, "medidas": self.medicoes}

    def exportar_relatorio(self, pasta, nome=None):
        ctx = self.contexto_relatorio()
        nome = nome or " + ".join(a["nome"] for a in self.areas)[:60] or "Mina"
        feitos = ce.relatorio(ctx, self.areas, pasta, nome,
                              aviso=lambda t: self.avisos.append(str(t).strip()))
        return [str(f) for f in feitos]

    def salvar_planilha(self, caminho=None):
        """Grava as ERB/ERM como estão na tela. Mantém as colunas a mais
        (uma de observação, por exemplo) e a codificação do arquivo."""
        caminho = Path(caminho or self.planilha or (self.pasta / ce.INFRA_PADRAO))
        sep, cod, cols, linhas = ";", "utf-8", list(ce.COLUNAS_INFRA), []
        # "Salvar como" num arquivo novo parte da planilha aberta: senão a
        # coluna de observação (e as outras a mais) sumiam na cópia.
        origem = caminho if caminho.exists() else (
            Path(self.planilha) if self.planilha and Path(self.planilha).exists() else None)
        if origem is not None:
            txt, cod = ce._texto_da_planilha(origem)
            if txt.strip():
                prim = txt.splitlines()[0]
                sep = ";" if prim.count(";") >= prim.count(",") else ","
                todas = list(csv.reader(txt.splitlines(), delimiter=sep))
                cab = [c.strip().lower() for c in todas[0]]
                cols = cab + [c for c in ce.COLUNAS_INFRA if c not in cab]
                linhas = [dict(zip(cab, l)) for l in todas[1:] if any(x.strip() for x in l)]
        dec = (lambda v: f"{v:.7f}".replace(".", ",")) if sep == ";" else (lambda v: f"{v:.7f}")
        num = (lambda v: f"{v:g}".replace(".", ",")) if sep == ";" else (lambda v: f"{v:g}")
        por_nome = {ce._chave(l.get("nome")): l for l in linhas}
        for n, t in self.txs.items():
            l = por_nome.get(ce._chave(n))
            if l is None:
                l = {"nome": n}
                linhas.append(l); por_nome[ce._chave(n)] = l
            ativas = [b for b in BANDAS if t["wlan"][b]["ativa"]]
            l.update({
                "lat": "" if t.get("lat") is None else dec(t["lat"]),
                "lon": "" if t.get("lon") is None else dec(t["lon"]),
                "altura_m": num(t["altura_m"]), "perda_cabo_db": num(t["perda_cabo_db"]),
                "potencia_dbm": "", "ganho_dbi": "", "abertura_vertical": "",
                "potencia_24_dbm": num(t["wlan"]["2.4 GHz"]["potencia_dbm"]),
                "potencia_58_dbm": num(t["wlan"]["5.8 GHz"]["potencia_dbm"]),
                "ganho_24_dbi": num(t["wlan"]["2.4 GHz"]["ganho_dbi"]),
                "ganho_58_dbi": num(t["wlan"]["5.8 GHz"]["ganho_dbi"]),
                "abertura_vertical_24": num(t["wlan"]["2.4 GHz"]["abertura_vertical"])
                if t["wlan"]["2.4 GHz"]["abertura_vertical"] else "",
                "abertura_vertical_58": num(t["wlan"]["5.8 GHz"]["abertura_vertical"])
                if t["wlan"]["5.8 GHz"]["abertura_vertical"] else "",
                "inclinacao": num(t["inclinacao"]) if t.get("inclinacao") else "",
                "azimute": "" if t.get("azimute") is None else num(t["azimute"]),
                "abertura": "" if t.get("abertura") is None else num(t["abertura"]),
                "banda": ativas[0] if len(ativas) == 1 else "",
                "proposta": "sim" if t["proposta"] else "",
                "ativa": "" if (t["ativa"] and ativas) else "não"})
        caminho.parent.mkdir(parents=True, exist_ok=True)
        with open(caminho, "w", encoding="utf-8-sig" if cod == "utf-8" else cod,
                  newline="", errors="replace") as fh:
            w = csv.writer(fh, delimiter=sep, lineterminator="\r\n")
            w.writerow(cols)
            for l in linhas:
                w.writerow([l.get(c, "") for c in cols])
        with self.lock:
            self.planilha = str(caminho.resolve())
        self.salvar_config()
        return str(caminho)

    # ══════════════════ o que a tela lê ══════════════════
    def resumo(self):
        with self.lock:
            txs = []
            for n, t in self.txs.items():
                d = {k: t[k] for k in ("nome", "tipo", "lat", "lon", "altura_m", "perda_cabo_db",
                                       "azimute", "abertura", "inclinacao", "proposta", "ativa")}
                d["wlan"] = t["wlan"]
                d["calculada"] = n in self.calc
                c = self.calc.get(n)
                d["cota_antena_m"] = round(c.h_tx, 1) if c else None
                txs.append(d)
            return {"estado": dict(self.estado), "ocupado": self.ocupado(), "rev": self.rev,
                    "arquivos": [{"caminho": a, "nome": Path(a).name} for a in self.arquivos],
                    "planilha": self.planilha, "medicoes": [{"caminho": a, "nome": Path(a).name}
                                                            for a in self.arq_medicoes],
                    "n_medicoes": len(self.medicoes), "vistas": self.lista_vistas(),
                    "txs": txs, "bandas": BANDAS,
                    "prm": {k: self.prm[k] for k in PRM_EDITAVEIS},
                    "usar_calibracao": self.usar_calibracao,
                    "calibracao": self.resumo_calibracao(),
                    "avisos": self.avisos[-20:],
                    "ultima_exportacao": self.ultima_exportacao,
                    "carregado": self.mos is not None,
                    "escala": {"min": ce.ESCALA_MIN, "max": ce.ESCALA_MAX,
                               "ancoras": [[a, c] for a, c in ce._ANCORAS_CALOR]}}
