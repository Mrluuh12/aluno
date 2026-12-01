#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TESTES DO SITE SURVEY — motor_survey.py, coleta_rajant.py, site_survey.py
e survey_meshmapper.py

Um caso por correção da auditoria das métricas contra os .proto oficiais
do bcapi (bcapi-ref/proto/). Cada teste referencia o campo do protocolo
que justifica o comportamento esperado.

Regra que orienta todos os casos: campo que NÃO existe no protocolo não
pode virar 0 — 0 é indistinguível de "medido e sem ocorrência". Ou vira
None (e a série não é publicada), ou a métrica deixa de existir.

    python3 teste_survey.py
"""
import sys, types, unittest, tempfile, shutil, os, csv, inspect, re, pathlib, json, time
import sqlite3
from pathlib import Path
from unittest import mock

# ── rajant_api não é instalável em CI; o módulo faz sys.exit(1) sem ele ──
if 'rajant_api' not in sys.modules:
    _fake = types.ModuleType('rajant_api')
    class Breadcrumb:                     # stub: nenhum teste vai à rede
        def __init__(self, *a, **k): pass
    _fake.Breadcrumb = Breadcrumb
    sys.modules['rajant_api'] = _fake

import motor_survey as rm


# ══════════════════════════════════════════════════════════════════
# FIXTURE — State no formato text-format EXATO do State.proto
# ══════════════════════════════════════════════════════════════════
# Inclui de propósito a ARMADILHA `configuration`: ela repete os nomes
# wired / wireless / battery / general com os campos de CONFIGURAÇÃO,
# que não têm contador nenhum. Um parser que extraia do texto inteiro
# pega esses blocos e lê zero em tudo.
STATE = """
system {
  kernel: "3.18.20"
  platform: "ES1"
  uptime: 864000000.0
  idle: 691200000.0
  running: true
  bridgeup: true
  version: "11.25.0"
  freeMemory: 131072
  temperature: 4520
  bootCounter: 7
  reboot: false
  ipv4 {
    address: "10.188.96.140"
    subnet: "255.255.255.0"
  }
}
build {
  date: "2024-03-01"
  version: "11.25.0"
  number: "4471"
}
instamesh {
  arpDropped: 3
  arpRequests: 900
  arpTotal: 1200
  floodsDropped: 44
  packetsDropped: 120
  packetsMulticast: 5000
  packetsReceived: 900000
  packetsSent: 850000
  sourceFloodsDropped: 17
  timeWaited: 90
  discoveriesSourced: 12
  discoveriesPassed: 34
}
battery {
  hardwareRevision: "B"
  milliamps: 1500
  charging: false
  capacityPercent: 87
  temperatureCelsius: 31
  dischargeTimeMinutes: 210
  chargeTimeMinutes: 0
}
alertSystem {
  bestRadioRate: 866
  ledMode: "normal"
  alerts {
    index: 1
    type: WARNING
    message: "link marginal"
  }
  alerts {
    index: 2
    type: INFORMATION
    message: "config salva"
  }
}
gps {
  gpsSwitch {
    enabled: true
  }
  gpsPos {
    gpsTime: 143025.0
    gpsLat: "2743.8950S"
    gpsLong: "05004.1429W"
    gpsPrecisionH: 0.9
    gpsQuality: 1.0
    gpsSatsInView: 9
    gpsAlt: 812.5
  }
  gpsVel {
    gpsTrackDegreesTrue: 187.3
    gpsSpeedKnots: 22.95
    gpsSpeedKph: 42.5
  }
}
wireless {
  key: 1
  mac: "00:11:22:33:44:55"
  name: "wlan0"
  noise: -95
  channel: 149
  txpower: 23
  type: "5GHz"
  stats {
    rxBytes: 5000000
    rxPackets: 40000
    txBytes: 3000000
    txPackets: 30000
  }
  ap {
    key: 1
    essid: "MESH-OPERACAO"
    client {
      mac: "aa:bb:cc:00:00:01"
      rate: 650
      rssi: 38
      signal: -57
      age: 4
    }
    client {
      mac: "aa:bb:cc:00:00:02"
      rate: 780
      rssi: 41
      signal: -54
      age: 2
    }
    client {
      mac: "aa:bb:cc:00:00:03"
      rate: 520
      rssi: 29
      signal: -66
      age: 9
    }
  }
  peer {
    mac: "00:11:22:33:44:66"
    enabled: true
    cost: 120
    rate: 1300
    rssi: 42
    signal: -58
    age: 3
    ipv4Address: "10.188.96.141"
    stats {
      rxBytes: 900000
      txBytes: 700000
    }
  }
  peer {
    mac: "00:11:22:33:44:77"
    enabled: true
    cost: 340
    rate: 650
    rssi: 21
    signal: -81
    age: 11
  }
  channelActiveTime: 100000
  channelBusyTime: 22000
  channelReceiveTime: 9000
  channelTransmitTime: 6000
}
wired {
  key: 1
  mac: "00:11:22:33:44:88"
  masterMac: "00:11:22:33:44:88"
  aptState: APT_STATE_MASTER
  stats {
    rxBytes: 12000000
    rxPackets: 90000
    txBytes: 8000000
    txPackets: 70000
  }
  peer {
    mac: "00:11:22:33:44:99"
    enabled: true
    cost: 10
    ipv4Address: "10.188.96.142"
  }
  name: "eth0"
  ipv4 {
    address: "10.188.96.140"
  }
}
wired {
  key: 2
  mac: "00:11:22:33:44:aa"
  aptState: APT_STATE_NONE
  stats {
    rxBytes: 0
    rxPackets: 0
    txBytes: 0
    txPackets: 0
  }
  name: "eth1"
}
configuration {
  saved {
    general {
      name: "BC-MINA-01"
      notes: "backbone"
      groups {
        name: "MINA-NORTE"
      }
      groups {
        name: "BACKBONE"
      }
    }
    battery {
      warningThresholdMinutes: 30
      errorThresholdMinutes: 10
    }
    wired {
      name: "eth0"
      requestFallback: false
      speedMbps: 1000
    }
    wireless {
      name: "wlan0"
      ap {
        essid: "MESH-OPERACAO"
      }
    }
  }
}
"""


class BaseParser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = rm.parse_state(STATE)
        cls.s = cls.d["sistema"]
        cls.im = cls.d["instamesh"]
        cls.r = cls.d["radios"][0]
        cls.eth = {e["nome"]: e for e in cls.d["ethernet"]}


# ══════════════════════════════════════════════════════════════════
# 1. ARMADILHA `configuration`
# ══════════════════════════════════════════════════════════════════
class TestBlocoConfiguration(BaseParser):
    """State e Config têm mensagens de mesmo nome; o parser tem de ler o
    bloco de ESTADO, não o de configuração."""

    def test_wired_vem_do_estado_nao_da_config(self):
        # Config.Wired tem name/requestFallback/speedMbps e nenhum contador.
        self.assertEqual(self.eth["eth0"]["rx_bytes"], 12000000)
        self.assertEqual(self.eth["eth0"]["tx_bytes"], 8000000)

    def test_apenas_duas_portas_a_config_nao_vira_porta(self):
        self.assertEqual(len(self.d["ethernet"]), 2)

    def test_bateria_vem_de_state_battery_nao_de_config_battery(self):
        # Config.Battery só tem warning/errorThresholdMinutes. Se o parser
        # pegasse esse bloco, capacityPercent viria 0.
        self.assertEqual(self.s["bateria"]["pct"], 87)

    def test_nome_vem_de_configuration_saved_general_name(self):
        # Buscar `name:` na configuration inteira pegaria "MINA-NORTE"
        # (nome de grupo) ou "eth0" (nome de porta).
        self.assertEqual(self.s["nome"], "BC-MINA-01")


# ══════════════════════════════════════════════════════════════════
# 2. CAMPOS INVENTADOS — nunca podem virar 0
# ══════════════════════════════════════════════════════════════════
class TestCamposInexistentes(BaseParser):

    def test_sem_chaves_de_erro_de_ethernet(self):
        # CommStats = rxBytes, rxPackets, txBytes, txPackets. Ponto.
        for chave in ("rx_err","tx_err","rx_crc","rx_drop","tx_drop","mudancas"):
            self.assertNotIn(chave, self.eth["eth0"],
                             f"{chave} não existe em State.Wired/CommStats")

    def test_sem_chaves_de_radar_e_phy(self):
        for chave in ("radar_detec","radar_pulsos","phy"):
            self.assertNotIn(chave, self.r,
                             f"{chave} não existe em State.Wireless")

    def test_sem_txpower_por_peer(self):
        # State.Peer não tem txpower; só State.Wireless tem.
        self.assertNotIn("txpwr", self.r["peers"][0])

    def test_sem_session_state(self):
        self.assertNotIn("session_st", self.s)

    def test_sem_metricas_de_tensao(self):
        # Não existe bloco `sensors` em nenhum .proto.
        for chave in ("volt_v","volt_min_v","volt_max_v","bateria_v"):
            self.assertNotIn(chave, self.s)

    def test_instamesh_sem_campos_inventados(self):
        for chave in ("unicast","ovf","undel_rx","undel_tx"):
            self.assertNotIn(chave, self.im,
                             f"{chave} não consta de State.InstaMesh")

    def test_metricas_removidas_nao_existem_mais(self):
        for nome in ("m_volt","m_volt_min","m_volt_max","m_bateria",
                     "m_session_state","m_r_radar","m_r_pulsos","m_r_phy",
                     "m_p_txpwr","m_e_rx_err","m_e_tx_err","m_e_rx_crc",
                     "m_e_rx_drop","m_e_tx_drop","m_e_mudancas",
                     "m_im_unicast","m_im_ovf","m_im_undel_rx","m_im_undel_tx"):
            self.assertFalse(hasattr(rm, nome), f"{nome} deveria ter sido removida")


# ══════════════════════════════════════════════════════════════════
# 3. InstaMesh — campos reais
# ══════════════════════════════════════════════════════════════════
class TestInstaMesh(BaseParser):

    def test_contadores_reais(self):
        self.assertEqual(self.im["pkt_tx"], 850000)
        self.assertEqual(self.im["pkt_rx"], 900000)
        self.assertEqual(self.im["pkt_drop"], 120)
        self.assertEqual(self.im["floods"], 44)
        self.assertEqual(self.im["arp"], 1200)

    def test_campos_novos_aproveitados(self):
        # sourceFloodsDropped e packetsMulticast existiam e não eram lidos.
        self.assertEqual(self.im["src_floods"], 17)
        self.assertEqual(self.im["multicast"], 5000)


# ══════════════════════════════════════════════════════════════════
# 4. APT / link ethernet
# ══════════════════════════════════════════════════════════════════
class TestAPT(BaseParser):

    def test_apt_state_usa_enum_do_proto(self):
        # APT_STATE_MASTER = 0, APT_STATE_NONE = 2
        self.assertEqual(self.eth["eth0"]["apt_int"], 0)
        self.assertEqual(self.eth["eth1"]["apt_int"], 2)

    def test_apt_master_derivado_de_aptstate(self):
        # aptMaster/isMaster não existem; deriva de Wired.aptState == MASTER
        self.assertTrue(self.s["apt_master"])

    def test_link_inferido(self):
        self.assertTrue(self.eth["eth0"]["link"])    # MASTER + peer
        self.assertFalse(self.eth["eth1"]["link"])   # NONE, sem peer

    def test_peers_por_porta(self):
        self.assertEqual(self.eth["eth0"]["peers_eth"], 1)
        self.assertEqual(self.eth["eth1"]["peers_eth"], 0)

    def test_apt_master_falso_sem_porta_master(self):
        st = STATE.replace("aptState: APT_STATE_MASTER", "aptState: APT_STATE_SLAVE")
        self.assertFalse(rm.parse_state(st)["sistema"]["apt_master"])


# ══════════════════════════════════════════════════════════════════
# 5. Clientes de AP — contagem de blocos
# ══════════════════════════════════════════════════════════════════
class TestClientesAP(BaseParser):

    def test_conta_blocos_client(self):
        # State.Wireless.AP tem `repeated Client client`; não há clientCount.
        self.assertEqual(self.r["aps"][0]["clients"], 3)

    def test_total_por_radio(self):
        self.assertEqual(self.r["total_cli"], 3)

    def test_ap_entra_sem_campo_enabled(self):
        # State.Wireless.AP NÃO tem `enabled`. Exigi-lo zerava a lista de APs.
        self.assertEqual(len(self.r["aps"]), 1)
        self.assertEqual(self.r["aps"][0]["essid"], "MESH-OPERACAO")


# ══════════════════════════════════════════════════════════════════
# 6. Peers — SNR, taxa, IP opcional
# ══════════════════════════════════════════════════════════════════
class TestPeers(BaseParser):

    def test_taxa_dividida_por_10(self):
        # bc_livestats.py oficial: pv.rate / 10 = Mbps
        self.assertEqual(self.r["peers"][0]["taxa"], 130.0)

    def test_snr_e_sinal_menos_ruido(self):
        # signal=-58, noise=-95  ->  SNR = 37 dB
        # A conta antiga (rssi - abs(noise)) dava 42-95 = -53.
        self.assertEqual(self.r["peers"][0]["snr"], 37)
        self.assertEqual(self.r["peers"][1]["snr"], 14)   # -81 - (-95)

    def test_peer_sem_ipv4_nao_e_descartado(self):
        # ipv4Address é `optional` em State.Peer: exigir descartava o enlace
        # inteiro, com taxa, custo, RSSI e SNR junto.
        self.assertEqual(len(self.r["peers"]), 2)
        self.assertTrue(self.r["peers"][1]["ip"].startswith("mac:"))

    def test_good_peers_usa_snr_correto(self):
        # Só o primeiro peer tem SNR > 30 dB.
        self.assertEqual(self.r["good_peers"], 1)

    def test_custo_do_vizinho_nao_entra_no_laudo(self):
        # O laudo não usa custo (26/10/2026): nem do vizinho nem da rota.
        self.assertNotIn("custo", self.r["peers"][0])
        self.assertNotIn("first_hop", self.r)


# ══════════════════════════════════════════════════════════════════
# 7. GPS
# ══════════════════════════════════════════════════════════════════
class TestGPS(BaseParser):

    def test_nmea_convertido(self):
        self.assertAlmostEqual(self.s["gps_lat"], -27.7316, places=3)
        self.assertAlmostEqual(self.s["gps_lon"], -50.0690, places=3)
        self.assertEqual(self.s["gps_fix"], 1)

    def test_velocidade_em_kph_sem_reconverter(self):
        # gpsSpeedKph JÁ está em km/h. O parser antigo lia `speed`
        # (inexistente) e ainda multiplicava por 1,852.
        self.assertEqual(self.s["gps_vel"], 42.5)

    def test_rumo_de_gpstrackdegreestrue(self):
        # `course`/`heading`/`track` não existem no Gps.proto.
        self.assertEqual(self.s["gps_rumo"], 187.3)

    def test_campos_de_qualidade(self):
        self.assertEqual(self.s["gps_sats"], 9)
        self.assertEqual(self.s["gps_alt"], 812.5)
        self.assertEqual(self.s["gps_hdop"], 0.9)

    def test_fallback_para_knots(self):
        st = STATE.replace("    gpsSpeedKph: 42.5\n", "")
        # 22.95 kn * 1.852 = 42.5 km/h
        self.assertAlmostEqual(rm.parse_state(st)["sistema"]["gps_vel"], 42.5, places=1)

    def test_sem_velocidade_fica_none_nao_zero(self):
        st = STATE.replace("    gpsSpeedKnots: 22.95\n", "").replace(
            "    gpsSpeedKph: 42.5\n", "")
        self.assertIsNone(rm.parse_state(st)["sistema"]["gps_vel"])

    def test_gpsswitch_desligado_invalida_posicao(self):
        st = STATE.replace("enabled: true", "enabled: false", 1)
        d = rm.parse_state(st)
        self.assertIsNone(d["sistema"]["gps_lat"])
        self.assertEqual(d["sistema"]["gps_fix"], 0)


# ══════════════════════════════════════════════════════════════════
# 8. Sistema — temperatura, CPU, bateria, alertas
# ══════════════════════════════════════════════════════════════════
class TestSistema(BaseParser):

    def test_temperatura_centi_grau(self):
        self.assertEqual(self.s["temp_c"], 45.2)

    def test_temperatura_grau_inteiro(self):
        # Firmware que publica o grau direto não pode virar 0,45 °C.
        st = STATE.replace("temperature: 4520", "temperature: 45")
        self.assertEqual(rm.parse_state(st)["sistema"]["temp_c"], 45.0)

    def test_cpu_none_na_primeira_coleta(self):
        # cpuLoad não existe; a carga vem do delta de idle/uptime e exige
        # duas coletas. None = não publica (0 seria "CPU ociosa", mentira).
        self.assertIsNone(self.s["cpu_pct"])

    def test_cpu_expoe_idle_bruto(self):
        self.assertEqual(self.s["cpu_idle"], 691200000.0)
        self.assertEqual(self.s["uptime_raw"], 864000000.0)

    def test_bateria_completa(self):
        b = self.s["bateria"]
        self.assertEqual(b["pct"], 87)
        self.assertEqual(b["ma"], 1500)
        self.assertEqual(b["temp_c"], 31)
        self.assertEqual(b["desc_min"], 210)
        self.assertFalse(b["carregando"])

    def test_sem_bateria_tudo_none(self):
        # Modelo sem bateria: nenhuma série publicada, nada de zeros.
        st = rm.remover_bloco(STATE, 'battery')
        b = rm.parse_state(st)["sistema"]["bateria"]
        self.assertTrue(all(v is None for v in b.values()))

    def test_alert_system(self):
        self.assertEqual(self.s["best_rate"], 866)
        self.assertEqual(self.s["alertas"], 2)

    def test_reboot_e_bridge(self):
        self.assertEqual(self.s["reboot"], 0)
        self.assertTrue(self.s["bridge"])

    def test_grupos(self):
        self.assertEqual(self.s["grupos"], "MINA-NORTE|BACKBONE")

    def test_ip_e_modelo(self):
        self.assertEqual(self.s["ip"], "10.188.96.140")
        self.assertEqual(self.s["modelo"], "ES1")


# ══════════════════════════════════════════════════════════════════
# 9. Rádio — canal, ruído, ocupação
# ══════════════════════════════════════════════════════════════════
class TestRadio(BaseParser):

    def test_campos_basicos(self):
        self.assertEqual(self.r["nome"], "wlan0")
        self.assertEqual(self.r["canal"], 149)
        self.assertEqual(self.r["freq"], "5GHz")
        self.assertEqual(self.r["ruido"], -95)
        self.assertEqual(self.r["txpwr"], 23)

    def test_stats_do_radio(self):
        self.assertEqual(self.r["rx_bytes"], 5000000)
        self.assertEqual(self.r["tx_pkts"], 30000)

    def test_ocupacao_de_canal(self):
        self.assertEqual(self.r["ch_active"], 100000)
        self.assertEqual(self.r["busy_pct"], 22.0)
        self.assertEqual(self.r["rx_pct"], 9.0)


# ══════════════════════════════════════════════════════════════════
# 10. CPU derivada — precisa de duas coletas
# ══════════════════════════════════════════════════════════════════
class TestCPUDerivada(unittest.TestCase):
    """100 * (1 - Δidle/Δuptime). A razão é adimensional: vale para
    segundos ou milissegundos, desde que os dois campos usem a mesma
    unidade."""

    def setUp(self):
        rm._ultimo.clear()

    def _coleta(self, ip, uptime, idle, ts):
        st = STATE.replace("uptime: 864000000.0", f"uptime: {uptime}") \
                  .replace("idle: 691200000.0",   f"idle: {idle}")
        return rm.calcular_taxas(ip, rm.parse_state(st), ts)

    def test_carga_75_pct(self):
        self._coleta("1.1.1.1", 1000.0, 500.0, 100.0)
        # +100 de uptime, +25 de idle  ->  75% de carga
        d = self._coleta("1.1.1.1", 1100.0, 525.0, 200.0)
        self.assertEqual(d["sistema"]["cpu_pct"], 75.0)

    def test_maquina_ociosa(self):
        self._coleta("2.2.2.2", 1000.0, 500.0, 100.0)
        d = self._coleta("2.2.2.2", 1100.0, 600.0, 200.0)
        self.assertEqual(d["sistema"]["cpu_pct"], 0.0)

    def test_reboot_no_meio_nao_publica(self):
        # uptime volta a zero: delta negativo, resultado sem sentido.
        self._coleta("3.3.3.3", 100000.0, 90000.0, 100.0)
        d = self._coleta("3.3.3.3", 50.0, 40.0, 200.0)
        self.assertIsNone(d["sistema"]["cpu_pct"])

    def test_idle_por_nucleo_nao_publica(self):
        # Δidle > Δuptime (multicore) -> carga negativa -> não publica.
        self._coleta("4.4.4.4", 1000.0, 500.0, 100.0)
        d = self._coleta("4.4.4.4", 1100.0, 900.0, 200.0)
        self.assertIsNone(d["sistema"]["cpu_pct"])


# ══════════════════════════════════════════════════════════════════
# 11. publicar() nunca pode estourar
# ══════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════
# 12. Regressões de robustez já existentes
# ══════════════════════════════════════════════════════════════════






class TestRobustez(unittest.TestCase):

    def test_nmea_para_graus(self):
        self.assertAlmostEqual(rm.nmea_para_graus("2743.8950S"), -27.7316, places=3)
        self.assertAlmostEqual(rm.nmea_para_graus("05004.1429W"), -50.0690, places=3)
        self.assertIsNone(rm.nmea_para_graus(""))

    def test_state_vazio_nao_estoura(self):
        d = rm.parse_state("")
        self.assertEqual(d["radios"], [])
        self.assertEqual(d["ethernet"], [])
        self.assertFalse(d["sistema"]["apt_master"])

    def test_porta_sem_nome_recebe_rotulo(self):
        # label 'porta' vazio some do Grafana.
        st = 'wired {\n  aptState: APT_STATE_LINK\n  stats { rxBytes: 5 txBytes: 5 }\n}\n'
        self.assertEqual(rm.parse_state(st)["ethernet"][0]["nome"], "eth0")

    def test_extrair_blocos_aninhados(self):
        txt = "a {\n  b {\n    c: 1\n  }\n}\na {\n  d: 2\n}\n"
        self.assertEqual(len(rm.extrair_blocos(txt, 'a')), 2)

    def test_peers_ips(self):
        d = rm.parse_state(STATE)
        self.assertIn("10.188.96.141", d["peers_ips"])


# ══════════════════════════════════════════════════════════════════
# 13. SITE SURVEY CONTÍNUO — CSV a partir do Prometheus
# ══════════════════════════════════════════════════════════════════
class PromFalso:
    """Prometheus de mentira: devolve séries conforme a consulta pedida."""

    def __init__(self, series):
        self.series = series
        self.consultas = []

    def range(self, q, ini, fim, passo):
        self.consultas.append(q)
        for chave, resultado in self.series.items():
            if chave in q:
                return resultado
        return []


def _serie(rotulos, pares):
    return [{"metric": rotulos,
             "values": [[ts, str(v)] for ts, v in pares]}]




# ══════════════════════════════════════════════════════════════════
# 14. COLETA ACELERADA DOS MÓVEIS
# ══════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════
# 15. SURVEY ANEXADO AO PPT E FORMULÁRIO WEB
# ══════════════════════════════════════════════════════════════════







# ══════════════════════════════════════════════════════════════════
# 16. PAINEL HTML PRÓPRIO
# ══════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════
# 17. PERSISTÊNCIA DOS SURVEYS
# ══════════════════════════════════════════════════════════════════






class TestResumoSurvey(unittest.TestCase):
    """Percentual dentro de cada requisito Modular Mining."""

    def test_pct_dentro_de_cada_requisito(self):
        am = [{"radio": "A", "sinal": -60, "snr": 30, "rtt": 8,  "perda": 0.5},
              {"radio": "A", "sinal": -80, "snr": 15, "rtt": 150,"perda": 5.0},
              {"radio": "B", "sinal": -70, "snr": 25, "rtt": 20, "perda": 1.0}]
        r = rm.survey_resumo(am)
        self.assertEqual(r["amostras"], 3)
        self.assertEqual(r["radios"], 2)
        # RSSI > -75: dois de três
        self.assertAlmostEqual(r["sinal"]["pct_ok"], 66.7, places=1)
        self.assertAlmostEqual(r["snr"]["pct_ok"], 66.7, places=1)
        self.assertAlmostEqual(r["rtt"]["pct_ok"], 66.7, places=1)
        self.assertAlmostEqual(r["perda"]["pct_ok"], 66.7, places=1)

    def test_campo_sem_amostra_e_none_nao_zero_pct(self):
        # 0 % de aprovação e "não medido" são coisas diferentes.
        r = rm.survey_resumo([{"radio": "A", "sinal": -60}])
        self.assertIsNone(r["rtt"])
        self.assertIsNone(r["vazao"])
        self.assertIsNotNone(r["sinal"])

    def test_limiares_sao_os_da_modular(self):
        self.assertEqual(rm.REQUISITOS["sinal"][1], -75.0)
        self.assertEqual(rm.REQUISITOS["snr"][1],    20.0)
        self.assertEqual(rm.REQUISITOS["rtt"][1],   100.0)
        self.assertEqual(rm.REQUISITOS["perda"][1],   2.0)


# ══════════════════════════════════════════════════════════════════
# 18. CALIBRAÇÃO DA PROPAGAÇÃO
# ══════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════
# 19. FUNDO DE SATÉLITE E BBOX
# ══════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════
# 20. COMPARAÇÃO ENTRE SURVEYS E MEDIÇÕES MANUAIS
# ══════════════════════════════════════════════════════════════════






# ══════════════════════════════════════════════════════════════════
# 21. ENDPOINTS DO SURVEY (servidor real, sem mock)
# ══════════════════════════════════════════════════════════════════






class _BCFalso:
    """Rádio de mentira. `falhas` diz quantas consultas seguidas quebram."""
    def __init__(self, falhas=0, alcancavel=True, autentica=True, estado="ok"):
        self.falhas = falhas; self.alcancavel = alcancavel
        self.autentica = autentica; self._estado = estado
        self.logins = 0; self.consultas = 0; self.fechado = False

    def reachable(self):    return self.alcancavel
    def authenticate(self):
        self.logins += 1
        return self.autentica

    def get_state(self):
        self.consultas += 1
        if self.falhas > 0:
            self.falhas -= 1
            raise OSError("conexao caiu")
        return self._estado

    def close(self): self.fechado = True


class TestSessaoRadio(unittest.TestCase):
    """Sessão persistente: autenticar por amostra é o que mais pesa no BC."""

    def _sessao(self, bc, **kw):
        s = rm.SessaoRadio("10.0.0.1", 2300, "VIEW", "x", **kw)
        s._abrir = lambda: setattr(s, "bc", bc) or bc
        return s

    def test_autentica_uma_vez_e_reusa(self):
        bc = _BCFalso()
        s = self._sessao(bc)
        for _ in range(5):
            self.assertEqual(s.estado_bruto(), "ok")
        self.assertEqual(bc.consultas, 5)
        self.assertEqual(s.consultas, 5)

    def test_falha_isolada_nao_descarta_o_radio(self):
        bc = _BCFalso(falhas=1)
        s = self._sessao(bc, falhas_max=3)
        with self.assertRaises(OSError):
            s.estado_bruto()
        self.assertFalse(s.desistiu)
        # A sessão foi jogada fora para reautenticar do zero.
        self.assertIsNone(s.bc)
        self.assertEqual(s.estado_bruto(), "ok")
        self.assertEqual(s.falhas, 0, "sucesso zera o contador")

    def test_desiste_apos_n_falhas_seguidas(self):
        bc = _BCFalso(falhas=99)
        s = self._sessao(bc, falhas_max=3)
        for _ in range(3):
            with self.assertRaises(OSError): s.estado_bruto()
        self.assertTrue(s.desistiu)
        # Rádio descartado não é mais tentado: insistir atrasa o ciclo
        # inteiro, e o ciclo define a resolução do trajeto.
        antes = bc.consultas
        self.assertIsNone(s.estado_bruto())
        self.assertEqual(bc.consultas, antes)


class TestFiltroDeEstado(unittest.TestCase):
    """A rajant-api nem sempre expõe filtro de caminho e o nome do
    parâmetro muda entre versões — por isso é detectado, não assumido."""

    def setUp(self):  rm._FILTRO_ESTADO["param"] = None
    def tearDown(self): rm._FILTRO_ESTADO["param"] = None

    def test_sem_filtro_puxa_o_estado_inteiro(self):
        bc = _BCFalso()
        self.assertEqual(rm._get_state_filtrado(bc), "ok")
        self.assertEqual(rm._FILTRO_ESTADO["param"], "")

    def test_usa_o_filtro_quando_existe(self):
        vistos = {}
        class BC:
            def get_state(self, stateFilterPath=None):
                vistos["p"] = stateFilterPath; return "ok"
        self.assertEqual(rm._get_state_filtrado(BC()), "ok")
        self.assertEqual(rm._FILTRO_ESTADO["param"], "stateFilterPath")
        self.assertEqual(vistos["p"], list(rm.CAMINHOS_ESTADO))
        for ramo in ("gps", "wireless", "system"):
            self.assertIn(ramo, vistos["p"])

    def test_filtro_recusado_desliga_de_vez(self):
        # Aceita o argumento mas recusa o formato: não pode repetir o erro
        # a cada amostra de cada rádio.
        chamadas = []
        class BC:
            def get_state(self, path=None):
                chamadas.append(path)
                if path is not None: raise ValueError("formato invalido")
                return "ok"
        self.assertEqual(rm._get_state_filtrado(BC()), "ok")
        self.assertEqual(rm._FILTRO_ESTADO["param"], "")
        self.assertEqual(len(chamadas), 2)




class TestPersistenciaFonteEIntervalo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.con = rm.banco(str(Path(self.tmp) / "s.db"))

    def tearDown(self):
        self.con.close(); shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fonte_persiste_por_amostra(self):
        sid = rm.survey_criar(self.con, "s", time.time(), 10, ["CA-1"])
        rm.amostras_gravar(self.con, sid, [
            {"radio": "CA-1", "ts": 1, "lat": -27.7, "lon": -50.0,
             "fonte": "direto"},
            {"radio": "CA-1", "ts": 2, "lat": -27.7, "lon": -50.0,
             "fonte": "cache"}])
        fontes = [a["fonte"] for a in rm.survey_amostras(self.con, sid)]
        self.assertEqual(fontes, ["direto", "cache"])

    def test_intervalo_efetivo_persiste_no_fechamento(self):
        sid = rm.survey_criar(self.con, "s", time.time(), 10, ["CA-1"])
        rm.survey_fechar(self.con, sid, time.time(), intervalo_efetivo_s=14.2)
        self.assertEqual(rm.survey_obter(self.con, sid)["intervalo_efetivo_s"],
                         14.2)

    def test_banco_antigo_ganha_as_colunas_novas(self):
        # Migração: CREATE TABLE IF NOT EXISTS não acrescenta coluna.
        p = str(Path(self.tmp) / "velho.db")
        antigo = sqlite3.connect(p)
        antigo.executescript(
            "CREATE TABLE survey (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " nome TEXT NOT NULL, inicio REAL NOT NULL, fim REAL,"
            " intervalo_s INTEGER, radios TEXT, resumo TEXT,"
            " calibracao TEXT, criado_em REAL NOT NULL);"
            "CREATE TABLE amostra (survey_id INTEGER NOT NULL, radio TEXT,"
            " ts REAL, lat REAL, lon REAL);")
        antigo.commit(); antigo.close()
        con = rm.banco(p)
        try:
            cols = {r["name"] for r in con.execute("PRAGMA table_info(survey)")}
            self.assertIn("intervalo_efetivo_s", cols)
            cols_a = {r["name"] for r in con.execute("PRAGMA table_info(amostra)")}
            self.assertIn("fonte", cols_a)
        finally:
            con.close()


class TestInterferencia(unittest.TestCase):
    """A BC API nao tem varredura de espectro — verificado nos .proto. O
    que ela da e airtime, e dele sai a ocupacao por transmissor alheio."""

    IM = {k: 0 for k in ("pkt_tx", "pkt_drop", "pkt_rx", "arp",
                         "bytes_tx", "bytes_rx")}

    def _radio(self, ativo, busy, rx, tx):
        return {"nome": "wlan0", "ch_active": ativo, "ch_busy": busy,
                "ch_rx": rx, "ch_tx": tx, "rx_bytes": 0, "tx_bytes": 0,
                "rx_pkts": 0, "tx_pkts": 0, "canal": 149}

    def _pacote(self, r):
        return {"radios": [r], "ethernet": [],
                "sistema": {"idle": 0, "uptime": 0},
                "instamesh": dict(self.IM)}

    def _delta(self, ip, antes, agora, dt=60.0):
        t = time.monotonic()
        rm._ultimo[ip] = {"d": self._pacote(self._radio(*antes)), "ts": t - dt}
        return rm.calcular_taxas(ip, self._pacote(self._radio(*agora)),
                                 t)["radios"][0]

    def test_proto_nao_tem_varredura_de_espectro(self):
        # Se um dia a Rajant publicar isso, este teste avisa que da para
        # trocar a estimativa por medicao de verdade.
        raiz = pathlib.Path("bcapi-ref/proto")
        if not raiz.exists():
            self.skipTest("protos nao disponiveis")
        texto = " ".join(p.read_text(errors="ignore").lower()
                         for p in raiz.glob("*.proto"))
        for termo in ("spectrum", "spectral", "sweep"):
            self.assertNotIn(termo, texto,
                             f"'{termo}' apareceu no proto — reavaliar")

    def test_trafego_proprio_nao_conta_como_interferencia(self):
        # O caso que confunde: canal 50% ocupado, mas ocupado por NOS.
        r = self._delta("10.9.0.1", (1000,1000,1000,1000),
                        (61000, 31000, 21000, 10000))
        self.assertAlmostEqual(r["busy_pct"], 50.0, places=1)
        self.assertLess(r["interf_pct"], 5.0)

    def test_ocupacao_alheia_vira_interferencia(self):
        r = self._delta("10.9.0.2", (1000,1000,1000,1000),
                        (61000, 40000, 3000, 2000))
        self.assertAlmostEqual(r["interf_pct"], 60.0, places=1)

    def test_primeira_coleta_fica_sem_valor_nao_zero(self):
        # Contadores sao cumulativos desde o boot: sem delta, a razao
        # seria a media da vida inteira do radio.
        d = rm.calcular_taxas("10.9.0.3",
                              self._pacote(self._radio(61000,40000,3000,2000)),
                              time.monotonic())
        self.assertIsNone(d["radios"][0].get("interf_pct"))

    def test_parse_state_nao_inventa_valor_cumulativo(self):
        fonte = inspect.getsource(rm.parse_state)
        self.assertIn('"interf_pct":   None', fonte)

    def test_nao_negativa_quando_contadores_desalinham(self):
        # rx+tx > busy acontece com arredondamento do firmware.
        r = self._delta("10.9.0.4", (1000,1000,1000,1000),
                        (61000, 5000, 4000, 4000))
        self.assertGreaterEqual(r["interf_pct"], 0.0)

    def test_nao_e_requisito_modular_mas_e_analisavel(self):
        # Pô-la em REQUISITOS faria o resumo reportá-la como exigência
        # do cliente, o que ela não é.
        self.assertNotIn("interf", rm.REQUISITOS)
        op, lim, un, rot = rm.limite_de("interf")
        self.assertEqual((op, lim, un), ("<", 20.0, "%"))

    def test_limite_de_devolve_none_para_campo_sem_escala(self):
        self.assertIsNone(rm.limite_de("custo"))

    def test_tem_escala_de_mapa_e_de_kml(self):
        self.assertIn("interf", rm.ESCALAS)
        self.assertIn("interf", rm.FAIXAS_KML)
        self.assertEqual(rm.ESCALAS["interf"]["melhor"], "baixo")


    def test_amostra_do_survey_guarda_interferencia_e_canal(self):
        fonte = inspect.getsource(rm.amostras_gravar)
        self.assertIn("interf", fonte)
        self.assertIn("canal", fonte)




class TestShimSslWrapSocket(unittest.TestCase):
    """A rajant-api 0.1.1 faz `from ssl import wrap_socket`, removido no
    Python 3.12. O shim do topo do modulo e o que mantem o programa
    rodando em 3.12+ — sem ele, nao importa."""

    def test_shim_existe_no_topo_do_modulo(self):
        # Tem de vir ANTES do `from rajant_api import Breadcrumb`, senao
        # a biblioteca ja quebrou quando o shim seria instalado.
        fonte = pathlib.Path(__file__).resolve().parent.joinpath("motor_survey.py").read_text()
        i_shim = fonte.index("ssl.wrap_socket = _wrap")
        i_imp = fonte.index("from rajant_api import Breadcrumb")
        self.assertLess(i_shim, i_imp, "shim depois do import: tarde demais")

    def test_shim_reproduz_o_comportamento_antigo(self):
        # ssl.wrap_socket() com os padroes NAO validava certificado — os
        # BreadCrumbs usam autoassinado. O shim precisa manter isso, ou a
        # conexao passa a falhar onde antes funcionava.
        import ssl as _ssl
        fonte = pathlib.Path(__file__).resolve().parent.joinpath("motor_survey.py").read_text()
        trecho = fonte[:fonte.index("import re, json")]
        self.assertIn("cert_reqs=ssl.CERT_NONE", trecho)
        self.assertIn("check_hostname = False", trecho)

    def test_shim_nao_sobrescreve_quando_ja_existe(self):
        # Em Python <=3.11 a funcao original tem de continuar valendo.
        fonte = pathlib.Path(__file__).resolve().parent.joinpath("motor_survey.py").read_text()
        self.assertIn("if not hasattr(ssl, 'wrap_socket'):", fonte)

    def test_shim_faz_handshake_de_verdade(self):
        """Importar nao prova nada: o que importa e a conexao TLS."""
        import ssl as _ssl, socket, threading, tempfile, subprocess
        if not hasattr(_ssl, "wrap_socket"):
            self.skipTest("Python sem wrap_socket original para comparar")
        d = tempfile.mkdtemp()
        cert, chave = os.path.join(d, "c.pem"), os.path.join(d, "k.pem")
        r = subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-keyout",
             chave, "-out", cert, "-days", "1", "-nodes", "-subj",
             "/CN=bc-teste"], capture_output=True)
        if r.returncode != 0:
            self.skipTest("openssl indisponivel")

        ctx = _ssl.SSLContext(_ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, chave)
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0)); srv.listen(1)
        porta = srv.getsockname()[1]

        def atender():
            try:
                c, _ = srv.accept()
                with ctx.wrap_socket(c, server_side=True) as t:
                    t.sendall(b"OI")
            except Exception:
                pass
        threading.Thread(target=atender, daemon=True).start()

        # Reconstrói o shim isoladamente, do jeito que o módulo faz.
        def _wrap(sock, cert_reqs=_ssl.CERT_NONE, **kw):
            c = _ssl.SSLContext(_ssl.PROTOCOL_TLS_CLIENT)
            c.check_hostname = False; c.verify_mode = cert_reqs
            return c.wrap_socket(sock)
        soc = socket.socket(); soc.settimeout(5)
        con = _wrap(soc)
        try:
            con.connect(("127.0.0.1", porta))
            self.assertEqual(con.recv(16), b"OI")
            self.assertIsNotNone(con.cipher())
        finally:
            con.close(); srv.close(); shutil.rmtree(d, ignore_errors=True)


















class TestIdentidadeAnglo(unittest.TestCase):
    """As medidas vieram do Dashboard_Transporte do cliente: logo, titulo
    e regua caem nos mesmos pontos, senao os decks nao parecem da mesma
    familia."""

    def test_paleta_e_do_template_do_cliente(self):
        self.assertEqual(rm.ANGLO["azul"], "031795")
        self.assertEqual(rm.ANGLO["fonte"], "Calibri")

    def test_geometria_igual_a_do_template(self):
        self.assertEqual(rm.ANGLO["logo"], (0.30, 0.20, 1.50, 0.59))
        self.assertEqual(rm.ANGLO["titulo"], (1.80, 0.20, 9.73, 0.70))
        self.assertEqual(rm.ANGLO["regua_y"], 1.00)

    def test_sem_a_pasta_marca_o_slide_sai_sem_logo_em_vez_de_estourar(self):
        tmp = tempfile.mkdtemp(); cwd = os.getcwd()
        try:
            os.chdir(tmp)
            with mock.patch.object(rm, "DIR_MARCA", "pasta_que_nao_existe"):
                self.assertIsNone(rm._logo_anglo())
                from pptx import Presentation
                from pptx.util import Inches
                p = Presentation()
                p.slide_width = Inches(13.333); p.slide_height = Inches(7.5)
                s = rm.slide_anglo(p, "Teste")   # nao pode levantar
                self.assertTrue(any(sh.has_text_frame for sh in s.shapes))
        finally:
            os.chdir(cwd); shutil.rmtree(tmp, ignore_errors=True)


class TestDeckSurveyAnglo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cwd = os.getcwd(); os.chdir(self.tmp)
        con = rm.banco(); t0 = time.time() - 3600
        self.sid = rm.survey_criar(con, "Turno teste", t0, 10, ["CA-1"])
        linhas = []
        for b in ("2.4 GHz", "5.8 GHz"):
            for i in range(14):
                linhas.append({
                    "radio": "CA-1", "ts": t0 + i*10,
                    "lat": -27.73 + i*3e-4, "lon": -50.07 + i*3e-4,
                    "sinal": -60 - i*2.2, "snr": 32 - i*1.4, "ruido": -95,
                    "rtt": 8 + i, "perda": 0.1*i, "interf": 3.0 + i,
                    "banda": b, "servidor": "ERB-01", "fonte": "direto"})
        rm.amostras_gravar(con, self.sid, linhas)
        am = rm.survey_amostras(con, self.sid)
        rm.survey_fechar(con, self.sid, t0+200, rm.survey_resumo(am), {},
                         1, 0, intervalo_efetivo_s=11.0)
        con.close()

    def tearDown(self):
        os.chdir(self.cwd); shutil.rmtree(self.tmp, ignore_errors=True)

    def _deck(self):
        from pptx import Presentation
        import io as _io
        dados, nome = rm.ppt_survey_anglo(self.sid)
        self.assertTrue(nome.endswith(".pptx"))
        return Presentation(_io.BytesIO(dados)), nome

    def test_deck_e_so_de_survey(self):
        # Separado do relatorio semanal a pedido: nada de KPI, backbone
        # ou manutencao aqui.
        p, _ = self._deck()
        txt = " ".join(sh.text_frame.text for s in p.slides
                       for sh in s.shapes if sh.has_text_frame)
        self.assertIn("Site Survey", txt)
        for fora in ("Backbone", "Manutenções", "Change Management",
                     "Inventário", "KPIs da Semana"):
            self.assertNotIn(fora, txt, fora)

    def test_dimensao_e_identidade(self):
        from pptx.util import Inches
        p, _ = self._deck()
        self.assertEqual(p.slide_width, Inches(13.333))
        self.assertEqual(p.slide_height, Inches(7.5))
        fontes = {r.font.name for s in p.slides for sh in s.shapes
                  if sh.has_text_frame for par in sh.text_frame.paragraphs
                  for r in par.runs if r.font.name}
        self.assertEqual(fontes, {"Calibri"})

    def test_todo_slide_tem_logo(self):
        p, _ = self._deck()
        sem = [i for i, s in enumerate(p.slides)
               if not any(sh.shape_type == 13 for sh in s.shapes)]
        self.assertEqual(sem, [], f"slides sem logo: {sem}")

    def _tit(self, s):
        return next((sh.text_frame.text.replace("\n", " ")
                     for sh in s.shapes if sh.has_text_frame
                     and sh.text_frame.text.strip()
                     and sh.text_frame.text.strip()[0] not in "◂›"), "")

    def test_capa_indice_e_sumario_nessa_ordem(self):
        # O indice entra logo apos a capa: e por ele que se navega.
        p, _ = self._deck()
        self.assertIn("Site Survey de Rede", self._tit(p.slides[0]))
        self.assertIn("Índice", self._tit(p.slides[1]))
        self.assertIn("Sumário", self._tit(p.slides[2]))

    def test_graficos_nativos_com_medicao_real(self):
        # Nativo e nao imagem: quem recebe pode editar os dados. E com
        # MEDICAO, nao com o valor de exemplo que o template trazia.
        p, _ = self._deck()
        graf = [sh.chart for s in p.slides for sh in s.shapes
                if getattr(sh, "has_chart", False)]
        self.assertTrue(graf, "nenhum grafico nativo")
        for ch in graf:
            vals = [v or 0 for v in ch.series[0].values]
            self.assertAlmostEqual(sum(vals), 100.0, delta=0.6)

    def test_distribuicao_soma_cem_e_respeita_as_faixas(self):
        am = [{"sinal": v} for v in (-92, -83, -78, -73, -68, -63, -58, -48)]
        rot, pct, un = rm.distribuicao(am, "sinal")
        self.assertEqual(un, "dBm")
        self.assertEqual(len(rot), len(rm.FAIXAS_KML["sinal"]))
        self.assertAlmostEqual(sum(pct), 100.0, delta=0.2)

    def test_distribuicao_sem_medicao_nao_inventa(self):
        rot, pct, un = rm.distribuicao([{"sinal": None}], "sinal")
        self.assertEqual(pct, [])

    def test_indice_liga_todos_os_slides(self):
        p, _ = self._deck()
        A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
        sl = list(p.slides)
        def alvo(sh, s):
            for hl in sh._element.iter(A + "hlinkClick"):
                rid = hl.get(R + "id")
                if not rid: continue
                try:
                    tp = s.part.rels[rid].target_part
                    return next(j for j, x in enumerate(sl) if x.part is tp)
                except Exception:
                    return "quebrado"
            return None
        idx = sl[1]
        alvos = [alvo(sh, idx) for sh in idx.shapes]
        alvos = [a for a in alvos if a is not None]
        self.assertGreaterEqual(len(alvos), len(sl) - 2)
        self.assertNotIn("quebrado", alvos)

    def test_todo_slide_tem_volta_para_o_indice(self):
        p, _ = self._deck()
        sem = [i for i, s in enumerate(p.slides) if i > 1 and not any(
            sh.has_text_frame and "ÍNDICE" in sh.text_frame.text
            for sh in s.shapes)]
        self.assertEqual(sem, [], f"slides sem volta: {sem}")

    def test_survey_sem_amostras_falha_com_motivo(self):
        con = rm.banco()
        sid = rm.survey_criar(con, "Vazio", time.time(), 10, ["X"])
        con.close()
        with self.assertRaises(RuntimeError) as c:
            rm.ppt_survey_anglo(sid)
        self.assertIn("sem amostras", str(c.exception))






class TestServidorPorAmostra(unittest.TestCase):
    """Sem saber QUEM serviu cada ponto não dá para dizer 'esta área é
    servida pelo ERB-03' — que é a frase que o survey existe para produzir."""

    def _am(self, seq, radio="CA-01"):
        return [{"radio": radio, "ts": 1000 + i*10, "lat": -27.73, "lon": -50.07,
                 "sinal": -70, "servidor": s} for i, s in enumerate(seq)]

    def test_amostra_grava_o_servidor(self):
        # A coluna tem de existir no INSERT, senão o dado morre na gravação.
        fonte = inspect.getsource(rm.amostras_gravar)
        self.assertIn("servidor", fonte)


    def test_estavel_nao_gera_handover(self):
        r = rm.analisar_servidores(self._am(["A"]*6))
        self.assertEqual(r["n_handovers"], 0)
        self.assertEqual(r["n_pingpong"], 0)

    def test_troca_de_servidor_e_handover(self):
        r = rm.analisar_servidores(self._am(["A","A","B","B"]))
        self.assertEqual(r["n_handovers"], 1)
        self.assertEqual(r["handovers"][0]["de"], "A")
        self.assertEqual(r["handovers"][0]["para"], "B")

    def test_pingpong_e_ida_e_volta_nao_cadeia(self):
        # A→B→A é disputa de área; A→B→C é só o veículo andando.
        self.assertEqual(rm.analisar_servidores(
            self._am(["A","B","A"]))["n_pingpong"], 1)
        self.assertEqual(rm.analisar_servidores(
            self._am(["A","B","C"]))["n_pingpong"], 0)

    def test_cobertura_por_bc_com_percentual(self):
        r = rm.analisar_servidores(self._am(["A","A","A","B"]))
        self.assertEqual(r["cobertura"]["A"]["amostras"], 3)
        self.assertEqual(r["cobertura"]["A"]["pct"], 75.0)

    def test_radio_sem_servidor_e_listado(self):
        r = rm.analisar_servidores(
            [{"radio": "X", "ts": 1, "lat": -27.7, "lon": -50.0, "sinal": -70}])
        self.assertEqual(r["radios_sem_servidor"], ["X"])

    def test_handover_de_um_radio_nao_contamina_outro(self):
        am = self._am(["A", "A"], "CA-01") + self._am(["B", "B"], "CA-02")
        self.assertEqual(rm.analisar_servidores(am)["n_handovers"], 0)






class TestKmlSurvey(unittest.TestCase):
    """O KML existe porque a rede da mina bloqueia o satélite do PNG; o
    Google Earth já traz o dele."""

    NS = "{http://www.opengis.net/kml/2.2}"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cwd = os.getcwd(); os.chdir(self.tmp)
        self.cfg = rm.configparser.ConfigParser()
        rm.cfg_relatorio(self.cfg)
        self.sv = {"nome": "Turno manhã", "inicio": 1_700_000_000,
                   "fim": 1_700_003_600, "intervalo_s": 10,
                   "intervalo_efetivo_s": 14}
        self.am = []
        for k in range(12):
            self.am.append({
                "radio": "CA-1001", "ts": 1_700_000_000 + k * 10,
                "lat": -27.7300 + k * 1e-4, "lon": -50.0700 + k * 1e-4,
                "sinal": -60 - k * 2.5, "snr": 32 - k * 1.5,
                "ruido": -95, "rtt": 8 + k, "perda": 0.1 * k,
                "banda": "5.8 GHz",
                "fonte": "cache" if k == 5 else "direto"})
        self.am.append({"radio": "ERB-01", "ts": 1_700_000_000,
                        "lat": -27.7295, "lon": -50.0710, "sinal": -48,
                        "snr": 40, "banda": "5.8 GHz", "fonte": "direto"})

    def tearDown(self):
        os.chdir(self.cwd); shutil.rmtree(self.tmp, ignore_errors=True)

    def _arvore(self, **kw):
        import zipfile, io as _io
        from xml.etree import ElementTree as ET
        dados, nome = rm.gerar_kml_survey(
            self.sv, self.am, {"ERB-01": (-27.7295, -50.0710)},
            cfg=self.cfg, **kw)
        if nome.endswith(".kmz"):
            txt = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        else:
            txt = dados.decode()
        return ET.fromstring(txt), txt, nome

    def test_xml_bem_formado_e_kmz_zipado(self):
        raiz, txt, nome = self._arvore()
        self.assertTrue(nome.endswith(".kmz"))
        self.assertEqual(raiz.tag, self.NS + "kml")

    def test_coordenadas_em_lon_lat(self):
        # Trocar a ordem joga a mina para o outro lado do planeta — é o
        # erro clássico de KML e não aparece em nenhuma validação de XML.
        raiz, _, _ = self._arvore()
        for c in raiz.iter(self.NS + "coordinates"):
            for tr in (c.text or "").split():
                lon, lat = (float(x) for x in tr.split(",")[:2])
                self.assertTrue(-51 < lon < -49, f"lon fora: {lon}")
                self.assertTrue(-28 < lat < -27, f"lat fora: {lat}")

    def _abas(self, raiz):
        """As abas de grandeza: dentro da pasta "Grandeza" (botão de rádio)."""
        doc = raiz.find(self.NS + "Document")
        g = [f for f in doc.findall(self.NS + "Folder")
             if f.find(self.NS + "name").text == "Grandeza"]
        return g[0].findall(self.NS + "Folder") if g else []

    def _subpastas(self, raiz, aba):
        for f in self._abas(raiz):
            if (f.find(self.NS + "name").text or "").startswith(aba):
                return [g.find(self.NS + "name").text
                        for g in f.findall(self.NS + "Folder")]
        return []

    def test_pastas_esperadas(self):
        raiz, _, _ = self._arvore()
        doc = raiz.find(self.NS + "Document")
        nomes = [f.find(self.NS + "name").text
                 for f in doc.findall(self.NS + "Folder")]
        # Equipamento NAO entra por padrão: com uma dezena de BCs a camada
        # de alfinetes cobre justamente a medição.
        self.assertFalse(any(n.startswith("BreadCrumbs") for n in nomes), nomes)
        # A grandeza virou ABA, dentro de "Grandeza"; o resto é subpasta.
        self.assertIn("Grandeza", nomes)
        self.assertIn("RSSI", [f.find(self.NS + "name").text
                               for f in self._abas(raiz)])
        sub = self._subpastas(raiz, "RSSI")
        # Rotas saiu do padrão: o rastro agora e o GroundOverlay do calor.
        self.assertTrue(any(n.startswith("Medições") for n in sub), sub)
        self.assertTrue(any(n.startswith("Fora do requisito") for n in sub), sub)

    def test_equipamento_volta_quando_pedido(self):
        # Quem quer o inventario no mesmo arquivo liga a chave; o padrao e
        # nao poluir o mapa.
        self.cfg.set("relatorio", "kmz_com_equipamentos", "true")
        try:
            raiz, _, _ = self._arvore()
        finally:
            self.cfg.set("relatorio", "kmz_com_equipamentos", "false")
        doc = raiz.find(self.NS + "Document")
        nomes = [f.find(self.NS + "name").text
                 for f in doc.findall(self.NS + "Folder")]
        self.assertTrue(any(n.startswith("BreadCrumbs") for n in nomes), nomes)

    def test_uma_aba_por_grandeza_so_a_primeira_visivel(self):
        # Ligadas juntas, os pontos de seis grandezas se empilham no mesmo
        # lugar e o mapa nao diz nada.
        raiz, txt, _ = self._arvore(campos=["sinal", "snr", "rtt"])
        vis = [(f.find(self.NS + "name").text, f.find(self.NS + "visibility").text)
               for f in self._abas(raiz)]
        self.assertEqual([n for n, _ in vis], ["RSSI", "SNR", "Latência"])
        self.assertEqual([x for _, x in vis], ["1", "0", "0"])
        # Botão de rádio: ligar uma grandeza desliga a outra.
        self.assertIn("<listItemType>radioFolder</listItemType>", txt)
        self.assertIn("<name>Grandeza</name><open>1</open><styleUrl>#radio", txt)

    def test_campo_com_operador_menor_nao_quebra_o_xml(self):
        # "Fora do requisito — < 20 %" sem escape torna o arquivo INTEIRO
        # ilegivel, e nenhuma grandeza de "menor e melhor" abria.
        for campo in ("rtt", "perda", "interf", "ruido"):
            raiz, txt, _ = self._arvore(campo=campo)
            self.assertNotIn("— < ", txt)
            self.assertIsNotNone(raiz)

    def test_pasta_fora_do_requisito_conta_certo(self):
        raiz, _, _ = self._arvore(campo="sinal")
        esperado = sum(1 for a in self.am
                       if a.get("sinal") is not None and a["sinal"] <= -75)
        for aba in self._abas(raiz):
            for f in aba.findall(self.NS + "Folder"):
                nome = f.find(self.NS + "name").text or ""
                if nome.startswith("Fora do requisito"):
                    n = sum(1 for _ in f.iter(self.NS + "Placemark"))
                    self.assertEqual(n, esperado)
                    return
        self.assertTrue(esperado == 0, "pasta Fora sumiu tendo pontos ruins")

    def test_fora_do_requisito_comeca_desligada(self):
        # Ligada por padrão ela cobre os pontos bons e o mapa fica só
        # vermelho — a leitura honesta é ligar quando se quer triar.
        _, txt, _ = self._arvore()
        self.assertIn("<visibility>0</visibility>", txt)

    def test_cor_segue_a_faixa_da_grandeza(self):
        # MetaGeek/Oscium (-90, -80, -70, -67), o -75 Modular e as divisões
        # em -85 e -60. Um valor dentro de cada faixa.
        for v, esperado in ((-95, "4A0E4E"), (-88, "5C0000"),
                            (-83, "B70404"), (-78, "FF0000"),
                            (-72, "F26A00"), (-69, "DD9F17"),
                            (-64, "3EAD30"), (-55, "1E6B1E"),
                            (-40, "1E6B1E")):
            self.assertEqual(rm.cor_da_leitura(v, "sinal"), esperado,
                             f"{v} dBm")

    def test_faixas_sao_monotonas(self):
        # Limites fora de ordem fariam _bucket_cor devolver a cor errada
        # sem erro nenhum.
        for campo, faixas in rm.FAIXAS_KML.items():
            lims = [l for l, _ in faixas]
            self.assertEqual(lims, sorted(lims), campo)

    def test_sem_medicao_fica_cinza_nao_verde(self):
        self.assertEqual(rm._bucket_cor(None, rm.FAIXAS_KML["sinal"]), "808080")

    def test_balao_omite_campo_sem_medicao(self):
        b = rm._balao_amostra({"radio": "CA-1", "sinal": -70, "snr": None})
        self.assertIn("RSSI", b)
        self.assertNotIn("SNR", b, "campo sem medição virou linha na tabela")

    def test_balao_marca_amostra_vinda_do_cache(self):
        b = rm._balao_amostra({"radio": "CA-1", "sinal": -70, "fonte": "cache"})
        self.assertIn("cache do exporter", b)

    def test_balao_marca_valor_fora_do_requisito(self):
        self.assertIn("(fora)", rm._balao_amostra({"radio": "x", "sinal": -80}))
        self.assertNotIn("(fora)", rm._balao_amostra({"radio": "x", "sinal": -60}))

    def test_sem_barra_de_tempo_e_com_a_hora_no_balao(self):
        # Com TimeStamp o Google Earth abre a barra de tempo e esconde o
        # que fica fora do intervalo (o print de campo tinha 9:43 a 10:08).
        raiz, txt, _ = self._arvore()
        self.assertEqual(sum(1 for _ in raiz.iter(self.NS + "TimeStamp")), 0)
        self.assertIn("<small>", txt)       # a hora vai no balão

    def test_campo_invalido_falha_dizendo_o_que_vale(self):
        with self.assertRaises(ValueError) as c:
            rm.gerar_kml_survey(self.sv, self.am, cfg=self.cfg, campo="vazao")
        self.assertIn("sinal", str(c.exception))

    def test_survey_sem_posicao_falha_com_motivo(self):
        with self.assertRaises(RuntimeError) as c:
            rm.gerar_kml_survey(self.sv, [{"radio": "x", "ts": 1}],
                                cfg=self.cfg)
        self.assertIn("georreferenciado", str(c.exception))

    def test_decimacao_preserva_ordem_e_informa_o_passo(self):
        pts = list(range(100))
        saida, passo = rm._decimar(pts, 10)
        self.assertEqual(passo, 10)
        self.assertLessEqual(len(saida), 10)
        self.assertEqual(saida, sorted(saida))
        self.assertEqual(rm._decimar(pts, 0)[1], 1, "teto 0 = sem decimação")
        self.assertEqual(rm._decimar(pts, 500)[1], 1)

    def test_nome_com_aspas_nao_quebra_o_xml(self):
        from xml.etree import ElementTree as ET
        self.sv["nome"] = 'Cava <Norte> & "Sul"'
        raiz, _, _ = self._arvore()      # levantaria ParseError se escapasse mal
        self.assertIn("Cava", raiz.find(self.NS + "Document")
                      .find(self.NS + "name").text)

    def _com_calor(self):
        cfg = rm.configparser.ConfigParser(); rm.cfg_relatorio(cfg)
        cfg.set("relatorio", "kmz_com_calor", "true")
        return cfg

    def test_trilha_continua_no_arquivo(self):
        import zipfile, io as _io
        dados, _ = rm.gerar_kml_survey(self.sv, self.am, cfg=self.cfg,
                                       campo="sinal")
        doc = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        self.assertIn("<name>Trajeto", doc)
        self.assertIn("<LineString>", doc)

    def test_abre_no_calor_com_a_trilha_desligada(self):
        # Campo, 28/09/2026: o calor no estilo do KMZ de referência é o
        # que se lê de relance; a trilha e as leituras ficam para consulta.
        import zipfile, io as _io
        dados, _ = rm.gerar_kml_survey(self.sv, self.am, cfg=self.cfg,
                                       campo="sinal")
        z = zipfile.ZipFile(_io.BytesIO(dados))
        doc = z.read("doc.kml").decode()
        i = doc.index("<GroundOverlay>")
        self.assertIn("<LatLonBox>", doc[i:])   # sem georreferência escorrega
        self.assertNotIn("<visibility>0</visibility>", doc[i:i + 300])
        t = doc.index(f"<name>{rm.CAMADA_DO_RASTRO}")
        self.assertIn("<visibility>0</visibility>", doc[t:t + 200])
        self.assertLess(i, t, "o calor vem antes da trilha na aba")
        self.assertIn("files/calor_sinal.png", z.namelist())
        # Ícones dentro do KMZ: sem internet na mina, os do Google não abrem.
        self.assertIn("files/pt_dot.png", z.namelist())
        self.assertNotIn("maps.google.com/mapfiles/kml/shapes/placemark_circle",
                         doc)
        self.assertIn("<LookAt>", doc)          # abre enquadrado

    def test_calor_so_onde_passou(self):
        # O que separa "medi aqui" de "acho que la deve dar": fora do raio
        # das amostras o raster tem de ser TRANSPARENTE.
        import zipfile, io as _io, numpy as np
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.image as mpimg
        dados, _ = rm.gerar_kml_survey(self.sv, self.am, cfg=self._com_calor(),
                                       campo="sinal")
        z = zipfile.ZipFile(_io.BytesIO(dados))
        png = [n for n in z.namelist() if "calor_" in n][0]
        img = mpimg.imread(_io.BytesIO(z.read(png)))
        alfa = img[..., 3]
        self.assertGreater((alfa < 0.02).mean(), 0.4,
                           "o calor cobriu quase tudo: virou cobertura")
        self.assertGreater(alfa.max(), 0.5, "o rastro saiu apagado")

    def test_radio_parado_nao_vira_bola_no_calor(self):
        # Um BC fixo dá dezenas de amostras no MESMO ponto: virava uma
        # bola isolada, e como ele enxerga o vizinho de perto, saía verde.
        # Eram as "bolas espalhadas e desconectadas" — e boa parte do
        # verde que nao batia com a mina.
        import zipfile, io as _io, math
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.image as mpimg
        am = []
        for k in range(30):        # movel RUIM, andando
            am.append({"radio": "CA-1", "lat": -27.730 + k*3e-4,
                       "lon": -50.070, "ts": k*5, "banda": "5.8 GHz",
                       "sinal": -80.0, "snr": 12.0, "ruido": -92.0})
        for k in range(30):        # fixo OTIMO, parado num ponto
            am.append({"radio": "ERB-9", "lat": -27.7255, "lon": -50.0669,
                       "ts": k*5, "banda": "5.8 GHz",
                       "sinal": -50.0, "snr": 42.0, "ruido": -95.0})
        dados, _ = rm.gerar_kml_survey(
            {"id": 1, "nome": "T", "inicio": 1756000000},
            am, {"ERB-9": (-27.7255, -50.0669)}, cfg=self._com_calor(),
            campo="sinal")
        z = zipfile.ZipFile(_io.BytesIO(dados))
        png = [n for n in z.namelist() if "calor_" in n][0]
        img = mpimg.imread(_io.BytesIO(z.read(png)))
        rgb, alfa = img[..., :3], img[..., 3]
        pintado = alfa > 0.4
        self.assertTrue(pintado.any(), "nao pintou nada")
        # Onde o BC PARADO esta, o raster tem de ser transparente: ele nao
        # percorreu nada. Olhar a media do quadro inteiro nao serve — o
        # rastro do movel tem area muito maior e afogaria a bola.
        doc = z.read("doc.kml").decode()
        import re as _re
        cx = {t: float(_re.search(rf"<{t}>([-\d.]+)</{t}>", doc).group(1))
              for t in ("north", "south", "east", "west")}
        n, m = img.shape[0], img.shape[1]
        # O PNG vai com norte no topo; não é quadrado.
        li = int((cx["north"] + 27.7255) / (cx["north"] - cx["south"]) * (n - 1))
        co = int((-50.0669 - cx["west"]) / (cx["east"] - cx["west"]) * (m - 1))
        if 0 <= li < n and 0 <= co < m:
            janela = alfa[max(0, li-6):li+7, max(0, co-6):co+7]
            self.assertLess(janela.max(), 0.25,
                            "o radio parado pintou uma bola no mapa "
                            f"(alfa {janela.max():.2f} na posicao dele)")
        # E o rastro do movel, a -80 dBm (abaixo do requisito -75), tem de
        # sair quente.
        med = rgb[pintado].mean(axis=0)
        self.assertGreater(med[0], med[1],
                           f"rastro saiu esverdeado (RGB {med})")

    def test_raio_acompanha_o_espacamento(self):
        # Raio menor que o vao entre amostras => nucleos nao se encontram
        # e o rastro vira colar de contas.
        fonte = inspect.getsource(rm.gerar_kml_survey)
        self.assertIn("espacamento_tipico(amostras_aba)", fonte)
        i = fonte.index("espacamento_tipico(amostras_aba)")
        trecho = fonte[i:i+260]
        self.assertIn("raio", trecho)

    def test_fita_parte_onde_houve_buraco(self):
        # A linha tinha saído do padrão por inventar reta entre pontos
        # distantes. Voltou partida nos buracos de medição: um salto de
        # 1 km no meio do trajeto vira dois trechos, não uma reta.
        am = [dict(a) for a in self.am if a["radio"] == "CA-1001"]
        for a in am[6:]:
            a["lat"] += 0.01                 # ~1,1 km para o norte
        dados, _ = rm.gerar_kml_survey(self.sv, am, cfg=self.cfg,
                                       campo="sinal")
        import zipfile, io as _io, re as _re
        doc = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        contornos = _re.findall(r"#lcontorno</styleUrl><LineString>", doc)
        self.assertEqual(len(contornos), 2)




    def test_todo_estilo_usado_na_rota_existe(self):
        # styleUrl sem Style faz o Google Earth desenhar linha branca.
        import re as _re
        _, txt, _ = self._arvore()
        usados = set(_re.findall(r"<styleUrl>#([lq][0-9A-F]{6}|lcontorno)"
                                 r"</styleUrl>", txt))
        defin = set(_re.findall(r'<Style id="([lq][0-9A-F]{6}|lcontorno)">',
                                txt))
        self.assertTrue(usados)
        self.assertEqual(usados - defin, set())

    def test_estilo_da_zona_saiu_com_a_pasta(self):
        # "zona" (o poligono) e "sugestao" (o alfinete do local
        # recomendado) continuaram sendo emitidos depois de a pasta
        # ZONAS-PROBLEMA sair do laudo: peso morto no arquivo, e um
        # <Style id> vivo para o que nao existe mais convida a
        # ressuscitar a pasta por engano.
        _, txt, _ = self._arvore()
        for sid in ("zona", "sugestao"):
            self.assertNotIn(f'<Style id="{sid}">', txt)
            self.assertNotIn(f"<styleUrl>#{sid}</styleUrl>", txt)

    def test_so_as_cores_usadas_viram_estilo(self):
        # Os pontos só emitem estilo para as cores que apareceram.
        import re as _re
        _, txt, _ = self._arvore()
        usados = set(_re.findall(r"<styleUrl>#q([0-9A-F]{6})</styleUrl>", txt))
        defin = set(_re.findall(r'<Style id="q([0-9A-F]{6})">', txt))
        self.assertEqual(defin - usados, set(), "estilo definido sem uso")
        # E o gradiente de 40 tons não existe mais em lugar nenhum.
        self.assertNotRegex(txt, r'<Style id="r[0-9A-F]{6}">')

    def test_rota_funde_trechos_de_mesma_cor(self):
        # Um Placemark por PAR de pontos dava mais de mil objetos por
        # radio, pesados de abrir e com emenda visivel entre segmentos.
        # Conta só as FITAS coloridas — antes o teste passava de carona
        # no contorno, que sempre tem todos os pontos.
        import re as _re
        am = [{"radio": "CA-1", "ts": k, "lat": -27.73 + k * 1e-4,
               "lon": -50.07, "sinal": -60.0 if k < 10 else -78.0}
              for k in range(20)]
        dados, _ = rm.gerar_kml_survey(self.sv, am, cfg=self.cfg,
                                       campo="sinal")
        import zipfile, io as _io
        doc = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        fitas = _re.findall(r"<styleUrl>#l([0-9A-F]{6})</styleUrl><LineString>"
                            r".*?<coordinates>([^<]*)</coordinates>", doc)
        self.assertEqual([c for c, _ in fitas], ["1E6B1E", "FF0000"],
                         "20 leituras em duas faixas viraram mais que 2 fitas")
        # Uma emenda na troca de cor, e cada fita com linha de verdade.
        a, b = ([tuple(p.split(",")[:2]) for p in xy.split()] for _, xy in fitas)
        self.assertEqual(a[-1], b[0])
        self.assertTrue(len(a) >= 2 and len(b) >= 2)

    def test_rota_tem_contorno_escuro(self):
        # Truque de cartografia: contorno por baixo deixa a linha legivel
        # tanto sobre satelite claro quanto escuro.
        _, txt, _ = self._arvore()
        self.assertIn('<Style id="lcontorno">', txt)
        self.assertIn("#lcontorno", txt)

    def test_todo_contorno_vem_antes_de_toda_cor(self):
        # Contorno intercalado por veículo cobria a cor do outro veículo
        # no cruzamento de pistas.
        am = self.am + [dict(a, radio="CA-2002", lon=a["lon"] + 2e-4)
                        for a in self.am if a["radio"] == "CA-1001"]
        dados, _ = rm.gerar_kml_survey(self.sv, am, cfg=self.cfg,
                                       campo="sinal")
        import zipfile, io as _io, re as _re
        doc = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        seq = _re.findall(r"<styleUrl>#(lcontorno|l[0-9A-F]{6})</styleUrl>",
                          doc)
        ult_contorno = max(i for i, x in enumerate(seq) if x == "lcontorno")
        pri_cor = min(i for i, x in enumerate(seq) if x != "lcontorno")
        self.assertLess(ult_contorno, pri_cor)

    def test_rota_nao_marca_inicio_nem_fim(self):
        # Retirados a pedido: com uma dezena de equipamentos, viravam duas
        # dezenas de alfinetes sem informacao de medicao nenhuma.
        _, txt, _ = self._arvore()
        self.assertNotIn("— inicio", txt)
        self.assertNotIn("— fim", txt)
        self.assertNotIn("rotaIni", txt)
        self.assertNotIn("rotaFim", txt)

    def test_cor_da_rota_nao_e_suavizada(self):
        # Foi pedido explicitamente: cada medicao com a SUA cor. Nem média
        # móvel nem gradiente contínuo: a cor é a faixa da legenda.
        fonte = inspect.getsource(rm.gerar_kml_survey)
        self.assertNotIn("mediana movel", fonte.replace("ó", "o"))
        self.assertNotIn("cor_continua(", fonte)
        self.assertIn("trilha_consolidada(", fonte)
        self.assertIn("_fita_por_amostra(",
                      inspect.getsource(rm.trilha_consolidada))

    def test_cada_trecho_mostra_a_leitura_mais_proxima(self):
        # A amostra é dona do caminho até o ponto médio com a vizinha. O
        # ponto onde a cor troca é exatamente o meio entre as duas
        # leituras — nenhum trecho mostra média nem cor interpolada.
        corrida = [{"lat": 0.0, "lon": 0.0, "sinal": -60.0},
                   {"lat": 0.0, "lon": 0.001, "sinal": -60.0},
                   {"lat": 0.0, "lon": 0.002, "sinal": -78.0},
                   {"lat": 0.0, "lon": 0.003, "sinal": -60.0}]
        f = rm._fita_por_amostra(corrida, "sinal", rm.FAIXAS_KML["sinal"])
        self.assertEqual([c for c, _, _ in f], ["1E6B1E", "FF0000", "1E6B1E"])
        self.assertEqual(f[0][1][-1], (0.0, 0.0015))   # meio entre 2ª e 3ª
        self.assertEqual(f[1][1], [(0.0, 0.0015), (0.0, 0.002), (0.0, 0.0025)])
        self.assertEqual(f[2][1][0], (0.0, 0.0025))
        self.assertEqual([v for _, _, v in f], [[-60.0, -60.0], [-78.0], [-60.0]])

    def test_fita_opaca_na_cor_exata_da_faixa(self):
        # Com alfa, o vermelho do chão da cava tingia o verde e a cor vista
        # deixava de ser a da faixa. Opaca = ff no alfa do KML (aabbggrr).
        _, txt, _ = self._arvore()
        self.assertIn("<width>6</width>", txt)
        self.assertIn('<Style id="l3EAD30"><LineStyle><color>ff30ad3e</color>',
                      txt)

    def test_leitura_isolada_nao_some_do_mapa(self):
        # Uma leitura sozinha entre dois buracos não tem linha a traçar,
        # mas é medição: sai como ponto na pasta do trajeto.
        am = [{"radio": "CA-1", "ts": 0, "lat": -27.73, "lon": -50.07,
               "sinal": -60.0},
              {"radio": "CA-1", "ts": 500, "lat": -27.70, "lon": -50.07,
               "sinal": -78.0}]
        dados, _ = rm.gerar_kml_survey(self.sv, am, cfg=self.cfg,
                                       campo="sinal")
        import zipfile, io as _io
        doc = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        trajeto = doc[doc.index("<name>Trajeto"):doc.index("<name>Medições")]
        self.assertEqual(trajeto.count("<Point>"), 2)
        self.assertIn("#qFF0000", trajeto)

    def test_legenda_vai_na_tela_de_cada_aba(self):
        # O print do Google Earth colado no slide leva a própria régua.
        import zipfile, io as _io
        dados, _ = rm.gerar_kml_survey(self.sv, self.am, cfg=self.cfg,
                                       campos=["sinal", "snr"])
        z = zipfile.ZipFile(_io.BytesIO(dados))
        doc = z.read("doc.kml").decode()
        self.assertEqual(doc.count("<ScreenOverlay>"), 2)
        self.assertIn("files/legenda_sinal.png", z.namelist())
        self.assertIn("files/legenda_snr.png", z.namelist())


    def test_kml_sem_compressao_quando_pedido(self):
        dados, nome = rm.gerar_kml_survey(self.sv, self.am, cfg=self.cfg,
                                          comprimir=False)
        self.assertTrue(nome.endswith(".kml"))
        self.assertTrue(dados.startswith(b"<?xml"))








class TestConfigSurvey(unittest.TestCase):
    def test_defaults_entram_junto_com_relatorio(self):
        # Em arquivo separado o operador nunca descobriria que existem.
        cfg = rm.configparser.ConfigParser()
        with mock.patch.object(rm, "CONFIG_FILE",
                               str(Path(tempfile.mkdtemp()) / "c.ini")):
            rm.cfg_relatorio(cfg)
        self.assertTrue(cfg.has_section("survey"))
        for k in ("max_threads", "timeout_s", "min_intervalo_s",
                  "falhas_para_pular", "usar_cache_fallback"):
            self.assertTrue(cfg.has_option("survey", k), k)


class TestIdentidadeNoSemanal(unittest.TestCase):
    """O semanal vira Anglo repintando o template do cliente, no fim da
    geração. O que se testa aqui é que a pele muda e o conteúdo não."""

    def _deck(self):
        """Um deck mínimo na paleta do template: capa + um slide de
        conteúdo com cartão, tabela e botão."""
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE

        p = Presentation()
        p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
        vazio = p.slide_masters[0].slide_layouts[6]

        def texto(s, x, y, w, h, txt, cor, tam=12):
            tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
            r = tb.text_frame.paragraphs[0].add_run(); r.text = txt
            r.font.name = "Calibri"; r.font.size = Pt(tam)
            r.font.color.rgb = RGBColor.from_string(cor)
            return tb

        # capa
        capa = p.slides.add_slide(vazio)
        capa.background.fill.solid()
        capa.background.fill.fore_color.rgb = RGBColor.from_string("0D2052")
        texto(capa, 0.9, 2.3, 11.5, 0.9, "RELATÓRIO SEMANAL", "FFFFFF", 40)
        # Subtítulo em tom de corpo: no template ele é A0B0CC, que vira
        # cinza — e cinza sobre o azul da capa some. Está aqui porque foi
        # exatamente o que apareceu no arquivo do cliente.
        texto(capa, 0.9, 3.25, 11.5, 0.45,
              "Infraestrutura de Telecom | Tecnologia de Mina", "A0B0CC", 16)

        # conteúdo
        s = p.slides.add_slide(vazio)
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = RGBColor.from_string("0D2052")
        texto(s, 0.55, 0.32, 11.3, 0.6, "1. Dashboard Executivo", "FFFFFF", 28)
        texto(s, 0.55, 0.92, 11.3, 0.32, "Resumo da semana", "A0B0CC")
        cart = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.55),
                                  Inches(1.55), Inches(4.0), Inches(1.5))
        cart.fill.solid(); cart.fill.fore_color.rgb = RGBColor.from_string("1A2744")
        cart.line.color.rgb = RGBColor.from_string("2A3A5C")
        # Rótulo BRANCO em cima do cartão: o cartão clareia, então este
        # branco tem de virar escuro ou o texto some. É o caso dos 174
        # runs brancos do template do cliente.
        texto(s, 0.75, 1.70, 3.6, 0.3, "DISPONIBILIDADE DA MALHA", "FFFFFF", 11)
        texto(s, 0.75, 2.05, 3.6, 0.85, "99,12%", "C8D0E0", 30)
        gf = s.shapes.add_table(2, 2, Inches(0.55), Inches(3.3),
                                Inches(6.0), Inches(0.8))
        for j, cab in enumerate(("Indicador", "Valor")):
            cel = gf.table.cell(0, j)
            cel.fill.solid(); cel.fill.fore_color.rgb = RGBColor.from_string("1A3A7A")
            r = cel.text_frame.paragraphs[0].add_run(); r.text = cab
            r.font.color.rgb = RGBColor.from_string("FFFFFF")
        for j, v in enumerate(("Disponibilidade", "OK")):
            cel = gf.table.cell(1, j)
            cel.fill.solid(); cel.fill.fore_color.rgb = RGBColor.from_string("152238")
            r = cel.text_frame.paragraphs[0].add_run(); r.text = v
            r.font.color.rgb = RGBColor.from_string("27AE60")
        bt = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(12.05),
                                Inches(0.28), Inches(1.05), Inches(0.34))
        bt.fill.solid(); bt.fill.fore_color.rgb = RGBColor.from_string("1A2744")
        r = bt.text_frame.paragraphs[0].add_run(); r.text = "◂ MENU"
        r.font.color.rgb = RGBColor.from_string("FFFFFF")
        bt.click_action.target_slide = capa
        return p

    # ── a pele muda ───────────────────────────────────────────





    # ── o conteúdo não muda ───────────────────────────────────



    # ── a marca ───────────────────────────────────────────────




    # ── contraste ─────────────────────────────────────────────

    # ── ligação com a geração ─────────────────────────────────

    def test_pode_ser_desligada(self):
        cfg = rm.configparser.ConfigParser()
        with mock.patch.object(rm, "CONFIG_FILE",
                               str(Path(tempfile.mkdtemp()) / "c.ini")):
            rm.cfg_relatorio(cfg)
        self.assertTrue(cfg.has_option("relatorio", "identidade_anglo"))
        self.assertTrue(cfg.getboolean("relatorio", "identidade_anglo"))


def _deck_de_secoes(titulos_e_subtitulos):
    """Deck com um slide por (título, subtítulo), no leiaute do template:
    o botão ◂ MENU em 0,28" — ACIMA do título, em 0,32"."""
    from pptx import Presentation
    from pptx.util import Inches
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    vazio = p.slide_masters[0].slide_layouts[6]
    for titulo, sub in titulos_e_subtitulos:
        s = p.slides.add_slide(vazio)
        bt = s.shapes.add_textbox(Inches(12.05), Inches(0.28),
                                  Inches(1.05), Inches(0.34))
        bt.text_frame.paragraphs[0].add_run().text = "◂ MENU"
        t = s.shapes.add_textbox(Inches(0.55), Inches(0.32),
                                 Inches(11.3), Inches(0.6))
        t.text_frame.paragraphs[0].add_run().text = titulo
        u = s.shapes.add_textbox(Inches(0.55), Inches(0.92),
                                 Inches(11.3), Inches(0.32))
        u.text_frame.paragraphs[0].add_run().text = sub
    return p




class TestMeshMapper(unittest.TestCase):
    """Leitura da captura do MeshMapper (a ferramenta da propria Rajant).

    A fixture e um recorte do arquivo REAL do cliente: 8 pontos, 3 peers
    por radio. Inventar o formato levaria a um leitor que so funciona
    contra a minha imaginacao.
    """
    EXEMPLO = Path(__file__).resolve().parent / "exemplos" / "meshmapper_exemplo.json"

    def setUp(self):
        if not self.EXEMPLO.exists():
            self.skipTest("fixture do MeshMapper ausente")
        self.sv, self.am, self.pr = rm.ler_meshmapper(str(self.EXEMPLO))

    def test_le_pontos_e_vizinhos(self):
        self.assertEqual(len(self.am), 8)
        self.assertTrue(self.pr)
        self.assertEqual(self.sv["movel"], "CA-1006")

    def test_signal_e_rssi_nao_sao_trocados(self):
        # No arquivo, "rssi" e SNR em dB e "signal" e RSSI em dBm. Trocar
        # os dois inverteria a escala inteira do relatorio.
        a = self.am[0]
        self.assertLess(a["sinal"], -30)      # dBm e negativo e grande
        self.assertGreater(a["snr"], 0)       # dB e positivo e pequeno
        self.assertLess(a["snr"], 60)

    def test_ruido_e_recuperado_de_signal_menos_snr(self):
        # Nao e estimativa: e o piso que o radio usou para calcular o SNR.
        for a in self.am:
            if a["sinal"] is None or a["snr"] is None: continue
            self.assertEqual(a["ruido"], a["sinal"] - a["snr"])

    def test_ponto_sem_enlace_nao_vira_sinal_zero(self):
        # Type "N/A" com custo INT_MAX significa SEM ROTA. Virar 0 dBm
        # seria publicar "medi e deu otimo" onde nao houve enlace.
        falso = {"signal": 0, "rssi": 0, "cost": 2147483647,
                 "rate": 0, "channel": 0, "freq": 0}
        a = rm._mm_amostra("X", 1.0, -18.9, -43.4, None, falso, None)
        self.assertIsNone(a["sinal"])
        self.assertIsNone(a["ruido"])
        self.assertFalse([k for k in a if "custo" in k])

    def test_banda_sai_da_frequencia(self):
        bandas = {a["banda"] for a in self.am if a["banda"]}
        self.assertTrue(bandas <= {"2.4 GHz", "5.8 GHz"}, bandas)

    def test_timestamp_e_utc(self):
        # O sufixo "UTC" do CSV e literal; tratar como hora local moveria
        # o trajeto no tempo.
        t = rm._mm_ts("2026-09-10 15:59:27 UTC")
        self.assertAlmostEqual(t, 1789055967.0, delta=1)

    def test_campos_sem_medicao_sao_identificados(self):
        # `ler_meshmapper` devolve a amostra crua; quem anexa o RSSI do
        # laudo e `cobertura_disponivel`, um passo depois — e os tres
        # caminhos de geracao (importar_meshmapper, survey_meshmapper.gerar
        # e a coleta ao vivo) o chamam antes de montar KMZ e PPT.
        rm.cobertura_disponivel(self.am, self.pr)
        campos = rm.campos_com_medicao(self.am)
        # O RSSI do laudo e `sinal_cob` — a melhor ERB/ERM do ponto. E
        # ele que vira aba e slide; `sinal` (o enlace escolhido) segue
        # nas amostras, mas nao abre camada propria.
        self.assertIn("sinal_cob", campos)
        self.assertNotIn("sinal", campos)
        self.assertIn("snr", campos)
        # O MeshMapper nao fornece nenhum destes.
        for c in ("rtt", "perda", "interf"):
            self.assertNotIn(c, campos)

    def test_grandeza_sem_medicao_nao_vira_slide(self):
        fonte = inspect.getsource(rm.ppt_survey_anglo)
        self.assertIn("if not any(a.get(campo) is not None for a in am_b):",
                      fonte)

    def test_importa_para_o_banco_e_gera_kmz(self):
        import tempfile, zipfile, io as _io
        tmp = tempfile.mkdtemp()
        con = rm.banco(str(Path(tmp) / "s.db"))
        try:
            sid, sv, am, pr = rm.importar_meshmapper(str(self.EXEMPLO), con)
            self.assertGreater(sid, 0)
            gravadas = rm.survey_amostras(con, sid)
            self.assertEqual(len(gravadas), len(am))
            cfg = rm.configparser.ConfigParser()
            with mock.patch.object(rm, "CONFIG_FILE",
                                   str(Path(tmp) / "c.ini")):
                rm.cfg_relatorio(cfg)
            dados, nome = rm.gerar_kml_survey(
                sv, am, cfg=cfg, campos=rm.campos_com_medicao(am))
            z = zipfile.ZipFile(_io.BytesIO(dados))
            self.assertIn("doc.kml", z.namelist())
            self.assertTrue([n for n in z.namelist() if n.endswith(".png")],
                            "KMZ do MeshMapper saiu sem o raster do calor")
        finally:
            con.close()

    def test_le_sem_a_rajant_api(self):
        # O gerador roda no notebook de quem mediu, sem a biblioteca e
        # sem rede. Sair com erro no import impediria justamente isso.
        fonte = inspect.getsource(rm)
        i = fonte.index("from rajant_api import Breadcrumb")
        j = fonte.index("def exigir_rajant_api")
        self.assertNotIn("sys.exit(1)", fonte[i:j])


class TestCoberturaDisponivel(unittest.TestCase):
    """Duas perguntas diferentes que viviam no mesmo numero.

    "existe sinal servivel aqui?"  -> melhor vizinho de INFRAESTRUTURA
    "a aplicacao funcionou aqui?"  -> enlace que o InstaMesh usou

    No arquivo do cliente elas divergiam muito: enlace entregue com
    mediana -88 dBm e 81% fora do requisito, contra cobertura de -66 dBm
    e 100% dentro. Reportar so a primeira leva a conclusao errada de que
    falta radio na area.

    Aquela apuracao e ANTERIOR ao recorte por banda e misturava 2,4 com
    5,8 GHz; os -66 dBm sao de 2,4 GHz num ponto cuja amostra e de 5,8.
    A regra vigente elege dentro da banda da amostra — ver
    `test_a_eleicao_acontece_dentro_da_banda_da_amostra`.
    """

    def _dados(self):
        am = [{"radio": "CA-1", "ts": 1.0, "lat": -18.92, "lon": -43.42,
               "sinal": -88.0, "snr": 20.0}]
        pr = [{"ponto": 1, "nome": "ERB-07", "sinal": -66.0, "snr": 30.0},
              {"ponto": 1, "nome": "CA-1021", "sinal": -40.0, "snr": 50.0},
              {"ponto": 1, "nome": "ERM-03", "sinal": -72.0, "snr": 25.0}]
        return am, pr

    def test_cobertura_usa_infra_e_nao_o_vizinho_mais_forte(self):
        # O mais forte (-40 dBm) e outro CAMINHAO: some quando ele sai, e
        # por isso nao caracteriza cobertura da area.
        am, pr = self._dados()
        rm.cobertura_disponivel(am, pr)
        self.assertEqual(am[0]["sinal_cob"], -66.0)
        self.assertEqual(am[0]["servidor_cob"], "ERB-07")
        self.assertTrue(am[0]["cob_e_infra"])

    def test_delta_mostra_o_que_ficou_na_mesa(self):
        am, pr = self._dados()
        rm.cobertura_disponivel(am, pr)
        self.assertAlmostEqual(am[0]["delta_cob"], 22.0, places=1)

    def test_sem_infra_cai_para_o_melhor_e_MARCA(self):
        # Sem ERB/ERM visivel, usa o melhor vizinho qualquer — mas
        # sinalizado. Silenciar isso apresentaria um caminhao de
        # passagem como cobertura da area.
        am = [{"radio": "CA-1", "ts": 1.0, "lat": -18.92, "lon": -43.42,
               "sinal": -88.0}]
        pr = [{"ponto": 1, "nome": "CA-1021", "sinal": -40.0, "snr": 50.0}]
        r = rm.cobertura_disponivel(am, pr)
        self.assertEqual(am[0]["sinal_cob"], -40.0)
        self.assertFalse(am[0]["cob_e_infra"])
        self.assertEqual(r["sem_infra"], 1)
        self.assertEqual(r["com_infra"], 0)

    def test_ponto_sem_vizinho_nao_inventa_cobertura(self):
        am = [{"radio": "CA-1", "ts": 1.0, "lat": -18.92, "lon": -43.42,
               "sinal": -88.0}]
        rm.cobertura_disponivel(am, [])
        self.assertIsNone(am[0].get("sinal_cob"))
        self.assertIsNone(am[0].get("delta_cob"))

    def test_cobertura_entra_no_resumo(self):
        am, pr = self._dados()
        rm.cobertura_disponivel(am, pr)
        r = rm.survey_resumo(am)
        self.assertIsNotNone(r.get("sinal_cob"))
        self.assertEqual(r["sinal_cob"]["pct_ok"], 100.0)   # -66 > -75
        self.assertEqual(r["sinal"]["pct_ok"], 0.0)         # -88 < -75

    def test_cobertura_e_a_primeira_aba_do_kmz(self):
        # Abrir pelo enlace entregue faz o leitor concluir "falta radio"
        # onde o problema e outro.
        # A aba de enlaces bons (régua de custo da Rajant) saiu do laudo em
        # 26/10/2026: o mapa abre na cobertura.
        self.assertEqual(rm.CAMPOS_KMZ[0], "sinal_cob")
        self.assertNotIn("enl_bons", rm.CAMPOS_KMZ)
        self.assertFalse([c for c in rm.CAMPOS_KMZ if "custo" in c])

    def test_a_eleicao_acontece_dentro_da_banda_da_amostra(self):
        # Medido no arquivo de exemplo: o mesmo ponto enxerga ERM-28 a
        # -71 dBm em 2,4 GHz e ERM-09 a -86 dBm em 5,8 GHz. A amostra e
        # de 5,8 GHz (a banda do enlace que atendeu) e sem recorte o -71
        # ia para o mapa de 5,8 GHz — 15 dB, a diferenca entre aprovado e
        # reprovado. Separar 2,4 e 5,8 em arquivos nao adianta se a
        # leitura de uma banda entra no mapa da outra.
        am = [{"radio": "CA-1", "ts": 1.0, "lat": -18.92, "lon": -43.42,
               "sinal": -89.0, "banda": "5.8 GHz"}]
        pr = [{"ponto": 1, "nome": "ERM-28", "sinal": -71.0, "snr": 22.0,
               "banda": "2.4 GHz"},
              {"ponto": 1, "nome": "ERM-09", "sinal": -86.0, "snr": 23.0,
               "banda": "5.8 GHz"}]
        rm.cobertura_disponivel(am, pr)
        self.assertEqual(am[0]["sinal_cob"], -86.0)
        self.assertEqual(am[0]["servidor_cob"], "ERM-09")
        self.assertEqual(am[0]["snr_cob"], 23.0)
        self.assertAlmostEqual(am[0]["delta_cob"], 3.0, places=1)

    def test_sem_vizinho_na_banda_fica_buraco_e_nao_a_outra_banda(self):
        # Buraco no mapa se le como "nao medi". Pintado com a medida da
        # outra banda, se le como medicao — e mente.
        am = [{"radio": "CA-1", "ts": 1.0, "lat": -18.92, "lon": -43.42,
               "sinal": -89.0, "banda": "5.8 GHz"}]
        pr = [{"ponto": 1, "nome": "ERM-28", "sinal": -71.0, "snr": 22.0,
               "banda": "2.4 GHz"}]
        r = rm.cobertura_disponivel(am, pr)
        self.assertIsNone(am[0].get("sinal_cob"))
        self.assertEqual(r["sem_vizinho_na_banda"], 1)

    def test_amostra_sem_banda_usa_todos_os_vizinhos(self):
        # A sondagem por API nem sempre traz a banda. Sem ela nao ha o
        # que recortar, e descartar tudo apagaria o mapa inteiro.
        am, pr = self._dados()
        rm.cobertura_disponivel(am, pr)
        self.assertEqual(am[0]["sinal_cob"], -66.0)

    def test_a_banda_do_arquivo_real_e_respeitada(self):
        # O mesmo, contra o recorte do arquivo do cliente em vez de
        # fixture inventada.
        exemplo = (Path(__file__).resolve().parent / "exemplos"
                   / "meshmapper_exemplo.json")
        if not exemplo.exists():
            self.skipTest("fixture do MeshMapper ausente")
        _, am, pr = rm.ler_meshmapper(str(exemplo))
        rm.cobertura_disponivel(am, pr)
        for a in am:
            if a.get("servidor_cob") is None: continue
            banda = rm._norm_banda(a["banda"])
            iguais = [p for p in pr
                      if p.get("nome") == a["servidor_cob"]
                      and rm._norm_banda(p.get("banda")) == banda]
            self.assertTrue(iguais, f"{a['servidor_cob']} nao existe em {banda}")

    def test_cobertura_tem_escala_e_faixas_proprias_registradas(self):
        self.assertIn("sinal_cob", rm.ESCALAS)
        self.assertIn("sinal_cob", rm.FAIXAS_KML)
        # Mesma regua do RSSI: e a mesma grandeza, de outra fonte.
        self.assertEqual(rm.ESCALAS["sinal_cob"]["req"],
                         rm.ESCALAS["sinal"]["req"])
        self.assertEqual(rm.FAIXAS_KML["sinal_cob"], rm.FAIXAS_KML["sinal"])

    def test_banco_guarda_as_colunas_de_cobertura(self):
        import tempfile
        con = rm.banco(str(Path(tempfile.mkdtemp()) / "s.db"))
        try:
            cols = {r["name"] for r in con.execute("PRAGMA table_info(amostra)")}
            for c in ("sinal_cob", "snr_cob", "servidor_cob", "delta_cob"):
                self.assertIn(c, cols)
        finally:
            con.close()

    def test_varios_arquivos_nao_cruzam_vizinhos(self):
        # Os numeros de ponto se repetem entre capturas: cruza-los ligaria
        # o vizinho de uma ao trajeto de outra.
        fonte = inspect.getsource(rm.importar_meshmapper_varios)
        self.assertIn("cobertura_disponivel(am_i, pr_i)", fonte)


class TestValorDoPixel(unittest.TestCase):
    """Como o raster escolhe o valor de cada pixel.

    A regra e vizinho mais proximo, nao media. Medido contra o arquivo do
    cliente: as amostras cruas davam 81% fora do requisito, o vizinho
    mais proximo 92% (area, nao tempo — sao grandezas diferentes) e a
    media ponderada dizia 100%, porque APAGAVA as poucas leituras boas ao
    promedia-las com as vizinhas ruins.
    """

    def _bb(self, pts, raio):
        import math
        las = [p["lat"] for p in pts]; los = [p["lon"] for p in pts]
        dlat = raio / 111320.0
        dlon = raio / (111320.0 * math.cos(math.radians(sum(las)/len(las))))
        return {"sul": min(las)-dlat, "norte": max(las)+dlat,
                "oeste": min(los)-dlon, "leste": max(los)+dlon}

    def _linha(self, valores, passo=0.0002):
        return [{"lat": -18.92 + i*passo, "lon": -43.42, "ts": float(i),
                 "sinal": v, "radio": "CA-1"} for i, v in enumerate(valores)]

    def test_todo_pixel_e_uma_leitura_real(self):
        # O que separa mapa de laudo: nenhum pixel pode mostrar um valor
        # que nao foi medido em lugar nenhum.
        import numpy as np
        pts = self._linha([-50.0, -90.0, -55.0, -85.0, -60.0])
        v, a = rm._calor_da_rota(pts, "sinal", self._bb(pts, 40.0), 40.0,
                                 n=200, esc=rm.ESCALAS["sinal"])
        self.assertIsNotNone(v)
        no_mapa = set(np.round(v[np.isfinite(v)], 3))
        medidos = {round(float(p["sinal"]), 3) for p in pts}
        self.assertEqual(no_mapa - medidos, set(),
                         "o raster inventou valor que nao foi medido")

    def test_leitura_boa_isolada_nao_e_apagada(self):
        # Era o defeito da media: uma leitura otima cercada de ruins
        # sumia. E justamente o ponto que interessa achar num survey.
        import numpy as np
        pts = self._linha([-90.0, -90.0, -45.0, -90.0, -90.0])
        v, a = rm._calor_da_rota(pts, "sinal", self._bb(pts, 40.0), 40.0,
                                 n=200, esc=rm.ESCALAS["sinal"])
        self.assertGreater(np.nanmax(v), -50.0,
                           "a leitura boa foi apagada pela vizinhanca")

    def test_mesmo_lugar_medido_duas_vezes_fica_a_pior(self):
        # Passar duas vezes no mesmo ponto: a operacao enfrenta as duas
        # leituras, e e a ruim que para o caminhao.
        import numpy as np
        pts = [{"lat": -18.92, "lon": -43.42, "ts": 1.0, "sinal": -50.0,
                "radio": "CA-1"},
               {"lat": -18.92, "lon": -43.42, "ts": 99.0, "sinal": -92.0,
                "radio": "CA-1"},
               {"lat": -18.9203, "lon": -43.42, "ts": 2.0, "sinal": -70.0,
                "radio": "CA-1"}]
        v, a = rm._calor_da_rota(pts, "sinal", self._bb(pts, 40.0), 40.0,
                                 n=200, esc=rm.ESCALAS["sinal"])
        # No pixel do ponto repetido tem de estar a leitura RUIM.
        i = np.unravel_index(np.nanargmin(v), v.shape)
        self.assertAlmostEqual(float(v[i]), -92.0, places=1)

    def test_pior_respeita_o_sentido_da_grandeza(self):
        # Em ruido, latencia, perda e interferencia o pior e o MAIOR.
        import numpy as np
        pts = [{"lat": -18.92, "lon": -43.42, "ts": 1.0, "rtt": 10.0,
                "radio": "CA-1"},
               {"lat": -18.92, "lon": -43.42, "ts": 99.0, "rtt": 180.0,
                "radio": "CA-1"},
               {"lat": -18.9203, "lon": -43.42, "ts": 2.0, "rtt": 30.0,
                "radio": "CA-1"}]
        v, a = rm._calor_da_rota(pts, "rtt", self._bb(pts, 40.0), 40.0,
                                 n=200, esc=rm.ESCALAS["rtt"])
        self.assertAlmostEqual(float(np.nanmax(v)), 180.0, places=1)

    def test_empate_e_na_resolucao_da_grade(self):
        # Com tolerancia grande, o empate disparava entre amostras
        # CONSECUTIVAS e o mapa inteiro pendia para o lado ruim: 95,8% da
        # area fora do requisito contra 91,9% pelo vizinho puro. Isso nao
        # e ser conservador, e distorcer.
        fonte = inspect.getsource(rm._calor_da_rota)
        self.assertIn("tol = max(px, py)", fonte)

    def test_nao_usa_media_ponderada(self):
        fonte = inspect.getsource(rm._calor_da_rota)
        self.assertNotIn("soma[i0:i1", fonte)
        self.assertIn("dmin", fonte)


class TestGeradorMeshMapper(unittest.TestCase):
    """A ferramenta separada: varios arquivos, juntos ou separados."""

    EXEMPLO = Path(__file__).resolve().parent / "exemplos" / "meshmapper_exemplo.json"

    def setUp(self):
        if not self.EXEMPLO.exists():
            self.skipTest("fixture do MeshMapper ausente")
        import importlib
        self.sm = importlib.import_module("survey_meshmapper")
        self.tmp = tempfile.mkdtemp()

    def test_junta_varios_num_relatorio_so(self):
        con = rm.banco(str(Path(self.tmp) / "s.db"))
        try:
            sid, sv, am, pr, org = rm.importar_meshmapper_varios(
                [str(self.EXEMPLO), str(self.EXEMPLO)], con)
            self.assertEqual(len(org), 2)
            # 5 + 5: o exemplo tem 8 leituras, 3 delas com a posição
            # exatamente repetida (equipamento parado) — ficam fora.
            self.assertEqual(len(am), 10)
            self.assertTrue(all(o["ok"] for o in org))
        finally:
            con.close()

    def test_arquivo_ruim_nao_derruba_os_outros(self):
        # Relatorio que engole arquivo ilegivel em silencio e pior que
        # relatorio que falta: a falha entra na lista de origens.
        con = rm.banco(str(Path(self.tmp) / "s.db"))
        try:
            sid, sv, am, pr, org = rm.importar_meshmapper_varios(
                [str(self.EXEMPLO), str(Path(self.tmp) / "nao_existe.kmz")], con)
            self.assertEqual(len(am), 5)
            ruins = [o for o in org if not o["ok"]]
            self.assertEqual(len(ruins), 1)
            self.assertIn("nao encontrado", ruins[0]["erro"])
        finally:
            con.close()

    def test_todos_ruins_falha_com_motivo(self):
        con = rm.banco(str(Path(self.tmp) / "s.db"))
        try:
            with self.assertRaises(RuntimeError):
                rm.importar_meshmapper_varios(
                    [str(Path(self.tmp) / "x.kmz")], con)
        finally:
            con.close()

    def test_amostra_guarda_de_qual_arquivo_veio(self):
        con = rm.banco(str(Path(self.tmp) / "s.db"))
        try:
            _, _, am, _, _ = rm.importar_meshmapper_varios(
                [str(self.EXEMPLO)], con)
            self.assertTrue(all(a.get("arquivo") for a in am))
        finally:
            con.close()

    def test_modo_separado_nao_sobrescreve(self):
        # Duas capturas do MESMO veiculo na MESMA hora produzem nomes de
        # saida iguais. Sem subpasta, uma sobrescrevia a outra em
        # silencio: a contagem dizia 6 relatorios e o disco tinha 3.
        import shutil
        a = Path(self.tmp) / "cap_a.json"
        b = Path(self.tmp) / "cap_b.json"
        shutil.copy(self.EXEMPLO, a); shutil.copy(self.EXEMPLO, b)
        saida = Path(self.tmp) / "out"
        feitos = self.sm.gerar([str(a), str(b)], str(saida), juntar=False,
                               fazer_ppt=False, fazer_excel=False,
                               aviso=lambda t: None)
        self.assertEqual(len(feitos), len({str(f) for f in feitos}),
                         "dois arquivos gravaram no mesmo caminho")
        self.assertTrue(all(f.exists() for f in feitos))

    def test_sem_arquivo_reclama_em_vez_de_estourar(self):
        with self.assertRaises(RuntimeError):
            self.sm.gerar([], self.tmp, aviso=lambda t: None)

    def test_sem_argumento_abre_a_janela(self):
        # O duplo clique no .exe caia no erro de uso do argparse e a
        # janela do console fechava na hora.
        fonte = inspect.getsource(self.sm.main)
        self.assertIn("if not a.arquivos:", fonte)
        self.assertIn("interface()", fonte)

    def test_gera_com_o_tkinter_bloqueado(self):
        # A geracao tem de rodar SEM interface: e assim na linha de
        # comando e num servidor sem tcl/tk.
        #
        # Em SUBPROCESSO de proposito. A primeira versao bloqueava o
        # tkinter no sys.modules deste processo, e isso quebrava QUATRO
        # testes de matplotlib depois — ele resolve o backend olhando o
        # sys.modules e guardava o estado corrompido para o resto da
        # sessao. O sintoma (ValueError em gridspec) nao lembrava nem de
        # longe a causa.
        import subprocess, textwrap
        saida = Path(self.tmp) / "sem_tk"
        codigo = textwrap.dedent(f"""
            import sys
            sys.modules["tkinter"] = None
            sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
            import survey_meshmapper as sm
            f = sm.gerar([{str(self.EXEMPLO)!r}], {str(saida)!r},
                         fazer_ppt=False, fazer_excel=False,
                         aviso=lambda t: None)
            assert f, "nao gerou nada"
            assert all(x.exists() for x in f), "arquivo prometido nao existe"
            print("OK", len(f))
        """)
        r = subprocess.run([sys.executable, "-c", codigo],
                           capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0,
                         f"gerar falhou sem tkinter:\n{r.stdout}\n{r.stderr}")
        self.assertIn("OK", r.stdout)

    def test_interface_avisa_quando_falta_tkinter(self):
        # Sem tcl/tk, a janela nao abre — mas o programa tem de dizer o
        # que fazer, nao morrer com stack trace.
        with mock.patch.dict(sys.modules, {"tkinter": None}):
            self.assertEqual(self.sm.interface(), 1)

    def test_spec_do_exe_nao_exclui_tkinter(self):
        # Herdar o exclude do spec do rajant_monitor geraria um .exe que
        # abre e fecha na hora, com o erro so no console que ninguem ve.
        spec = Path(__file__).resolve().parent / "build" / "survey_meshmapper.spec"
        if not spec.exists():
            self.skipTest("spec ausente")
        txt = spec.read_text(encoding="utf-8")
        i = txt.index("excludes=[")
        j = txt.index("]", i)
        self.assertNotIn("tkinter", txt[i:j])








class TestZeroDeVizinhoNaoEMedicao(unittest.TestCase):
    """O MeshMapper usa 0 para "conheco este vizinho mas ainda nao medi".

    A limpeza existia para o enlace servidor e NAO para a lista de
    vizinhos. Medido no arquivo real do CA-1006: o ERB-11 L2 aparecia com
    0 dBm em tres leituras, ganhava a eleicao de `cobertura_disponivel`
    (que escolhe por `max(sinal)`) e pintava tres pontos do trajeto de
    verde maximo, com "87 dB disponiveis e nao usados" no laudo.
    """

    def _json(self, sinal_viz, snr_viz=0):
        return {"bcc_version": "11.29.1",
                "configuration": {"interval": 1,
                                  "crumbMeta": {"name": "CA-1", "serialStr": "S1"}},
                "points": [{"unixTimeStamp": 1789148756000,
                            "gpsLat": -18.92, "gpsLong": -43.42, "gpsAlt": 800.0,
                            "numActivePeers": 2,
                            "traceInfo": {"path": {"name": "ERB-01", "signal": -88,
                                                   "rssi": 20, "cost": 5000,
                                                   "frequency": 5785, "channel": 157}},
                            "wlanPeers": {"wlan0": [
                                {"name": "ERB-11 L2", "signal": sinal_viz,
                                 "rssi": snr_viz, "cost": 4000,
                                 "frequency": 5785, "channel": 157,
                                 "ipaddr": "10.0.0.1", "mac": "aa:bb",
                                 "serialNumber": "S9"}]}}]}

    def test_vizinho_com_zero_vira_ausencia_e_nao_sinal_perfeito(self):
        sv, am, pr = rm._mm_do_json(self._json(0), "t")
        self.assertIsNone(pr[0]["sinal"])
        self.assertIsNone(pr[0]["snr"])
        self.assertIsNone(pr[0]["ruido"])

    def test_zero_nao_ganha_a_eleicao_da_cobertura(self):
        sv, am, pr = rm._mm_do_json(self._json(0), "t")
        rm.cobertura_disponivel(am, pr)
        # Sem vizinho medido, nao ha cobertura a declarar — e nunca 0 dBm.
        self.assertIsNone(am[0].get("sinal_cob"))
        self.assertIsNone(am[0].get("delta_cob"))

    def test_vizinho_medido_de_verdade_continua_passando(self):
        sv, am, pr = rm._mm_do_json(self._json(-66, 30), "t")
        self.assertEqual(pr[0]["sinal"], -66)
        rm.cobertura_disponivel(am, pr)
        self.assertEqual(am[0]["sinal_cob"], -66)
        self.assertAlmostEqual(am[0]["delta_cob"], 22.0, places=1)

    def test_custo_do_vizinho_nao_vai_para_o_laudo(self):
        d = self._json(-66, 30)
        d["points"][0]["wlanPeers"]["wlan0"][0]["cost"] = 2147483647
        sv, am, pr = rm._mm_do_json(d, "t")
        self.assertFalse([k for k in pr[0] if "custo" in k])

    def test_peer_sabe_quem_o_capturou(self):
        # Sem isso, juntar duas capturas daria a cada radio a vizinhanca
        # da outra: os numeros de ponto se repetem entre arquivos.
        sv, am, pr = rm._mm_do_json(self._json(-66, 30), "t")
        self.assertEqual(pr[0]["movel"], "CA-1")


class TestCapturaParada(unittest.TestCase):
    """Captura feita de um ponto fixo nao e trajeto.

    O MeshMapper ligado numa repetidora produz um arquivo com a MESMA
    estrutura do de um veiculo. A diferenca e o significado: 115 leituras
    empilhadas dentro de 0,5 m sao uma janela de TEMPO num lugar, nao um
    percurso. Rastro de calor disso sai como uma mancha de um pixel
    pintada com a escala de area — parece mapa e nao e.
    """

    def _am(self, n, passo_graus):
        return [{"radio": "R", "ts": 1789148756.0 + i, "sinal": -70.0,
                 "snr": 25.0, "banda": "5.8 GHz",
                 "lat": -18.894 + i * passo_graus, "lon": -43.4309}
                for i in range(n)]

    def test_radio_imovel_e_reconhecido_como_parado(self):
        # ~0,5 m de oscilacao de GPS, que foi o medido na ERM-12 real.
        am = self._am(115, 0.000002)
        self.assertTrue(rm.captura_parada(am))
        self.assertLess(rm.extensao_da_captura(am)["raio_m"], rm.RAIO_PARADO_M)

    def test_veiculo_andando_nao_e_parado(self):
        am = self._am(55, 0.00005)          # ~300 m de trajeto
        self.assertFalse(rm.captura_parada(am))

    def test_raio_e_a_maior_distancia_e_nao_o_desvio(self):
        # Ida e volta tem desvio pequeno e mesmo assim cobriu distancia.
        am = self._am(20, 0.0001) + self._am(20, 0.0001)[::-1]
        self.assertGreater(rm.extensao_da_captura(am)["raio_m"], 50)

    def test_sem_posicao_nao_inventa_extensao(self):
        self.assertIsNone(rm.extensao_da_captura(
            [{"radio": "R", "lat": None, "lon": None}]))
        self.assertFalse(rm.captura_parada([]))

    def test_nada_em_deslocamento_nao_gera_rastro_de_calor(self):
        # A regressao concreta: `moveis or amostras_aba` fazia a captura
        # parada cair de volta no conjunto inteiro e pintar tudo. Vale
        # para a fita e para o calor, pedido ou não.
        import zipfile, io as _io
        am = [{"radio": "ERM-12", "ts": 100.0 + k, "lat": -18.92 + k * 1e-7,
               "lon": -43.42, "sinal": -70.0, "banda": "5.8 GHz"}
              for k in range(40)]
        self.assertEqual(rm._amostras_do_rastro(am), [])
        cfg = rm.configparser.ConfigParser(); rm.cfg_relatorio(cfg)
        cfg.set("relatorio", "kmz_com_calor", "true")
        dados, _ = rm.gerar_kml_survey({"nome": "p", "inicio": 100.0}, am,
                                       cfg=cfg, campo="sinal")
        doc = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        self.assertNotIn("<name>Trajeto", doc,
                         "captura parada voltou a virar rabisco no mapa")
        self.assertNotIn("<GroundOverlay>", doc,
                         "captura parada voltou a virar mancha de um pixel")


class TestCensoDeVizinhos(unittest.TestCase):
    """O produto de uma captura parada: quem fala com aquele radio."""

    def _peers(self):
        # CA-9 e forte porem passageiro; ERB-1 e fraco porem permanente.
        p = []
        for ponto in range(1, 11):
            p.append({"movel": "ERM-12", "ponto": ponto, "ts": 100.0 + ponto,
                      "nome": "ERB-1", "sinal": -93.0, "snr": 16.0,
                      "custo": 5000.0, "banda": "5.8 GHz", "canal": 157,
                      "wlan": "wlan0", "ip": "10.0.0.1", "mac": "a", "serie": "S1"})
            if ponto <= 3:
                p.append({"movel": "ERM-12", "ponto": ponto, "ts": 100.0 + ponto,
                          "nome": "CA-9", "sinal": -58.0, "snr": 38.0,
                          "custo": 6000.0, "banda": "2.4 GHz", "canal": 6,
                          "wlan": "wlan2", "ip": "10.0.0.2", "mac": "b", "serie": "S2"})
        return p

    def test_uma_linha_por_vizinho_e_nao_por_leitura(self):
        c = rm.censo_vizinhos(self._peers(), 10)
        self.assertEqual(len(c), 2)
        self.assertEqual({x["nome"] for x in c}, {"ERB-1", "CA-9"})

    def test_presenca_separa_o_permanente_do_passageiro(self):
        c = {x["nome"]: x for x in rm.censo_vizinhos(self._peers(), 10)}
        # A mediana sozinha diria que o CA-9 e o melhor vizinho. A
        # presenca mostra que ele esteve em 30% dos pontos e foi embora.
        self.assertEqual(c["CA-9"]["presenca"], 30.0)
        self.assertEqual(c["ERB-1"]["presenca"], 100.0)

    def test_ordena_do_sinal_mais_forte_para_o_mais_fraco(self):
        c = rm.censo_vizinhos(self._peers(), 10)
        self.assertEqual(c[0]["nome"], "CA-9")

    def test_infra_e_marcada_pelo_padrao(self):
        c = {x["nome"]: x for x in rm.censo_vizinhos(self._peers(), 10)}
        self.assertTrue(c["ERB-1"]["infra"])
        self.assertFalse(c["CA-9"]["infra"])

    def test_vizinho_sem_leitura_valida_nao_recebe_percentual(self):
        # 0% se leria como "medi e reprovou", que e o oposto de "nao medi".
        c = rm.censo_vizinhos([{"movel": "E", "ponto": 1, "nome": "X",
                                "sinal": None, "snr": None, "custo": None}], 1)
        self.assertIsNone(c[0]["sinal"])
        self.assertIsNone(c[0]["pct_ok"])

    def test_sem_leitura_vai_para_o_fim_da_lista(self):
        pr = self._peers() + [{"movel": "ERM-12", "ponto": 1, "nome": "Z",
                               "sinal": None, "snr": None, "custo": None}]
        self.assertEqual(rm.censo_vizinhos(pr, 10)[-1]["nome"], "Z")

    def test_resumo_conta_infra_moveis_e_quem_passa_do_requisito(self):
        r = rm.resumo_do_censo(rm.censo_vizinhos(self._peers(), 10))
        self.assertEqual(r["vizinhos"], 2)
        self.assertEqual(r["infra"], 1)
        self.assertEqual(r["moveis"], 1)
        self.assertEqual(r["acima_req"], 1)      # so o CA-9, a -58 dBm
        self.assertEqual(r["constantes"], 1)     # so o ERB-1, em 100%

    def test_sitio_so_leva_os_peers_da_propria_captura(self):
        # Juntar duas capturas dava a cada radio a vizinhanca da outra.
        am = [{"radio": "ERM-12", "ts": 1.0 + i, "lat": -18.894, "lon": -43.43}
              for i in range(10)]
        pr = self._peers() + [{"movel": "OUTRO", "ponto": 1, "nome": "INTRUSO",
                               "sinal": -50.0, "snr": 40.0, "custo": 1.0}]
        s = rm.sitios_parados(am, pr)
        self.assertEqual(len(s), 1)
        self.assertNotIn("INTRUSO", {c["nome"] for c in s[0]["censo"]})


class TestKmlDePontosFixos(unittest.TestCase):
    """O mapa so desenha o que tem posicao medida.

    Um BreadCrumb NAO reporta onde estao os vizinhos dele — conferido nos
    arquivos reais do CA-1006 e da ERM-12: os campos de um peer sao
    channel, cost, encap, filtered, frequency, ipaddr, mac, name, rssi,
    serialNumber e signal. Desenhar o vizinho num lugar qualquer seria
    inventar geometria que ninguem mediu.
    """

    def _sitio(self, nome, lat, lon, viz):
        censo = [{"nome": n, "infra": True, "sinal": s, "snr": 20.0,
                  "presenca": 100.0, "bandas": ["5.8 GHz"], "canais": [157],
                  "interfaces": ["wlan0"], "ip": None, "mac": None,
                  "serie": None, "leituras": 1, "pontos": 1, "n_sinal": 1,
                  "sinal_p10": s, "sinal_p90": s, "sinal_min": s,
                  "sinal_max": s, "custo": 1.0, "pct_ok": 100.0,
                  "inicio": 1.0, "fim": 2.0} for n, s in viz]
        return {"nome": nome, "lat": lat, "lon": lon, "raio_m": 0.5,
                "pontos": 100, "censo": censo,
                "resumo": rm.resumo_do_censo(censo),
                "inicio": 1789148756.0, "fim": 1789148870.0}

    def _kml(self, sitios):
        import zipfile, io
        dados, nome = rm.gerar_kml_pontos_fixos(sitios)
        return zipfile.ZipFile(io.BytesIO(dados)).read("doc.kml").decode()

    def test_o_kml_e_xml_valido(self):
        # `&harr;` derrubava o documento inteiro: KML e XML, e XML so
        # conhece as cinco entidades predefinidas. Fora de CDATA nao vale.
        from xml.dom.minidom import parseString
        kml = self._kml([self._sitio("A", -18.89, -43.43, [("B", -70.0)]),
                         self._sitio("B", -18.90, -43.44, [("A", -84.0)])])
        parseString(kml)

    def test_vizinho_sem_captura_propria_nao_vira_ponto(self):
        kml = self._kml([self._sitio("A", -18.89, -43.43,
                                     [("SEM-POSICAO", -60.0)])])
        self.assertNotIn("<name>SEM-POSICAO</name>", kml)
        self.assertIn("nao no mapa", kml)      # declarado, nao escondido

    def test_enlace_entre_dois_capturados_e_desenhado(self):
        kml = self._kml([self._sitio("A", -18.89, -43.43, [("B", -70.0)]),
                         self._sitio("B", -18.90, -43.44, [("A", -70.0)])])
        self.assertIn("<LineString>", kml)
        self.assertIn("A ↔ B", kml)

    def test_enlace_assimetrico_fica_com_a_PIOR_das_duas_pontas(self):
        # E a ponta ruim que limita o enlace e decide se falta radio.
        kml = self._kml([self._sitio("A", -18.89, -43.43, [("B", -70.0)]),
                         self._sitio("B", -18.90, -43.44, [("A", -84.0)])])
        self.assertIn("RSSI -84 dBm", kml)
        self.assertNotIn("RSSI -70 dBm", kml)

    def test_um_sitio_so_nao_inventa_enlace(self):
        kml = self._kml([self._sitio("A", -18.89, -43.43, [("B", -70.0)])])
        self.assertNotIn("<LineString>", kml)

    def test_sem_posicao_nenhuma_falha_com_motivo(self):
        with self.assertRaises(RuntimeError):
            rm.gerar_kml_pontos_fixos([])


class TestSaidasDaCapturaParada(unittest.TestCase):
    """Ponta a ponta: o que sai quando o arquivo e de uma repetidora."""

    def _kmz(self, destino, parado=True):
        """Escreve um .kmz do MeshMapper de mentira e devolve o caminho."""
        import json as _json, zipfile
        passo = 0.000002 if parado else 0.00005
        pontos = []
        for i in range(12):
            pontos.append({
                "unixTimeStamp": 1789148756000 + i * 1000,
                "gpsLat": -18.894 + i * passo, "gpsLong": -43.4309,
                "gpsAlt": 890.0, "numActivePeers": 2,
                "traceInfo": {"path": {"name": "ERB-01", "signal": -80,
                                       "rssi": 22, "cost": 5000,
                                       "frequency": 5785, "channel": 157}},
                "wlanPeers": {"wlan0": [
                    {"name": "ERB-07", "signal": -70, "rssi": 30,
                     "cost": 4000, "frequency": 5785, "channel": 157,
                     "ipaddr": "10.0.0.7", "mac": "a", "serialNumber": "S7"},
                    {"name": "CA-1010", "signal": -67, "rssi": 29,
                     "cost": 8000, "frequency": 2437, "channel": 6,
                     "ipaddr": "10.0.0.8", "mac": "b", "serialNumber": "S8"}]}})
        d = {"bcc_version": "11.29.1",
             "configuration": {"interval": 1,
                               "crumbMeta": {"name": "ERM-12", "serialStr": "S0"}},
             "points": pontos}
        alvo = destino / ("parado.kmz" if parado else "andando.kmz")
        with zipfile.ZipFile(alvo, "w") as z:
            z.writestr("data.json", _json.dumps(d))
        return str(alvo)

    def test_repetidora_nunca_gera_rastro_de_calor(self):
        # A regra que nao depende de chave nenhuma: 115 leituras
        # empilhadas em meio metro NAO viram mapa de area.
        import tempfile, shutil, sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        tmp = Path(tempfile.mkdtemp())
        try:
            arq = self._kmz(tmp, parado=True)
            feitos = sm.gerar([arq], str(tmp / "out"), aviso=lambda t: None)
            nomes = [f.name for f in feitos]
            self.assertFalse(any(n.startswith("Survey_2") and n.endswith(".kmz")
                                 for n in nomes),
                             f"captura parada gerou rastro de calor: {nomes}")
            # Sem a chave, tambem nao sai o KMZ de vizinhanca: o laudo do
            # dia a dia e o de trajeto.
            self.assertFalse(any(n.startswith("Vizinhanca_") for n in nomes),
                             f"vizinhanca saiu sem a chave: {nomes}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_vizinhanca_sai_quando_a_chave_esta_ligada(self):
        import tempfile, shutil, sys as _sys, configparser
        from unittest import mock
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        tmp = Path(tempfile.mkdtemp())
        try:
            arq = self._kmz(tmp, parado=True)
            cfg = rm.cfg_relatorio(configparser.ConfigParser())
            cfg.set("relatorio", "vizinhanca", "true")
            with mock.patch.object(rm, "carregar_config", lambda *a, **k: cfg):
                feitos = sm.gerar([arq], str(tmp / "out"),
                                  aviso=lambda t: None)
            nomes = [f.name for f in feitos]
            self.assertTrue(any(n.startswith("Vizinhanca_") for n in nomes),
                            f"sem KMZ de vizinhanca: {nomes}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_veiculo_continua_gerando_o_rastro(self):
        import tempfile, shutil, sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        tmp = Path(tempfile.mkdtemp())
        try:
            arq = self._kmz(tmp, parado=False)
            feitos = sm.gerar([arq], str(tmp / "out"), aviso=lambda t: None)
            nomes = [f.name for f in feitos]
            self.assertTrue(any(n.endswith(".kmz") and "Vizinhanca" not in n
                                for n in nomes), f"sem rastro: {nomes}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_planilha_declara_que_a_captura_foi_parada(self):
        import tempfile, shutil, io as _io
        from openpyxl import load_workbook
        tmp = Path(tempfile.mkdtemp())
        try:
            import configparser
            sv, am, pr = rm.ler_meshmapper(self._kmz(tmp, parado=True))
            sv["cobertura"] = rm.cobertura_disponivel(am, pr)
            # O tipo de captura fica no Resumo SEMPRE: e o que impede ler
            # um laudo de ponto fixo como se fosse de area.
            dados, _ = rm.excel_do_meshmapper(sv, am, pr)
            wb = load_workbook(_io.BytesIO(dados))
            texto = " ".join(str(c.value) for c in
                             wb["Resumo"]["B"][:20] if c.value)
            self.assertIn("PARADA", texto)
            self.assertNotIn("Censo de Vizinhos", wb.sheetnames)
            cfg = rm.cfg_relatorio(configparser.ConfigParser())
            cfg.set("relatorio", "vizinhanca", "true")
            dados, _ = rm.excel_do_meshmapper(sv, am, pr, cfg)
            self.assertIn("Censo de Vizinhos",
                          load_workbook(_io.BytesIO(dados)).sheetnames)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestCamposDescartados(BaseParser):
    """Campos que o rádio mandava e o parser jogava fora.

    Os três primeiros são o que permite medir sinal na posição certa em
    vez de na posição de antes. Conferidos contra `bcapi-ref/proto/`.
    """

    def test_gpstime_e_lido(self):
        # Gps.proto: GPSPositionReport.gpsTime = 1 (float).
        self.assertEqual(self.s["gps_time"], 143025.0)

    def test_gpstime_vira_segundos_do_dia(self):
        # 14:30:25 = 14*3600 + 30*60 + 25
        self.assertEqual(self.s["gps_time_s"], 52225.0)

    def test_gpsquality_e_lido(self):
        # NMEA GGA: 0 inválido, 1 GPS, 2 DGPS, 4/5 RTK.
        self.assertEqual(self.s["gps_qual"], 1.0)

    def test_sem_gpstime_fica_none_nao_zero(self):
        st = STATE.replace("    gpsTime: 143025.0\n", "")
        d = rm.parse_state(st)["sistema"]
        self.assertIsNone(d["gps_time"])
        self.assertIsNone(d["gps_time_s"])


class TestGpsTimeParaSegundos(unittest.TestCase):
    """`Gps.proto` declara `optional float gpsTime = 1;` e NÃO diz a
    unidade. Por isso a conversão discrimina em vez de supor — e devolve
    None no que não encaixa, em vez de inventar uma hora."""

    def test_hora_nmea_hhmmss(self):
        self.assertEqual(rm.gps_time_para_segundos(174551.25), 63951.25)
        self.assertEqual(rm.gps_time_para_segundos(235959.99), 86399.99)

    def test_epoca_unix_e_reconhecida(self):
        # Improvável num float de 32 bits, mas reconhecida em vez de
        # virar hora absurda.
        self.assertEqual(rm.gps_time_para_segundos(1789148756.0), 63956.0)

    def test_valor_sem_unidade_conhecida_nao_vira_hora(self):
        for v in (999999.0, 126000.0, 246000.0):
            self.assertIsNone(rm.gps_time_para_segundos(v), f"aceitou {v}")

    def test_ausencia_e_zero_nao_viram_medida(self):
        for v in (None, 0, 0.0, "", "abc"):
            self.assertIsNone(rm.gps_time_para_segundos(v), f"aceitou {v!r}")

    def test_comparar_o_bruto_dispensa_a_conversao(self):
        # O uso principal — "a posição mudou?" — compara o valor bruto e
        # funciona em qualquer formato. Se esta invariante cair, a captura
        # passa a depender de adivinhar a unidade.
        a = rm.parse_state(STATE)["sistema"]["gps_time"]
        b = rm.parse_state(STATE.replace("gpsTime: 143025.0",
                                         "gpsTime: 143026.0"))["sistema"]["gps_time"]
        self.assertNotEqual(a, b)


class TestIdentidadeDoVizinho(unittest.TestCase):
    """State.Peer NÃO tem name nem serialNumber — conferido no
    `State.proto`: mac, enabled, cost, rate, rssi, signal, age, stats,
    encapId, ipv4Address. Quem fecha o nome é o `encapId`, que é a parte
    numérica do número de série.

    Verificado nos 40 vizinhos da captura real da ERM-12: 40 de 40.
    """

    ST = """
manufacturer {
  model: "ES1-2450CS"
  serial: 113345
}
wireless {
  name: "wlan0"
  channel: 157
  noise: -109
  peer {
    mac: "aa"
    enabled: true
    cost: 8523
    rate: 650
    rssi: 21
    signal: -88
    age: 3
    encapId: 97128
    ipv4Address: "10.188.97.170"
  }
}
"""

    def test_encapid_do_vizinho_e_lido(self):
        d = rm.parse_state(self.ST)
        self.assertEqual(d["radios"][0]["peers"][0]["encap"], 97128)

    def test_serial_numerico_do_proprio_radio_e_lido(self):
        d = rm.parse_state(self.ST)["sistema"]
        self.assertEqual(d["serial_num"], 113345)
        self.assertEqual(d["modelo_fab"], "ES1-2450CS")

    def test_sem_encapid_fica_none_nao_zero(self):
        st = self.ST.replace("    encapId: 97128\n", "")
        self.assertIsNone(rm.parse_state(st)["radios"][0]["peers"][0]["encap"])

    def test_coleta_filtrada_nao_traz_manufacturer(self):
        # `manufacturer` é o campo 190 do State, fora de gps/wireless/
        # system. Numa coleta filtrada ele não vem — e o certo é None,
        # não 0: serial 0 seria um rádio existente e errado.
        st = self.ST[self.ST.index("wireless {"):]
        d = rm.parse_state(st)["sistema"]
        self.assertIsNone(d["serial_num"])
        self.assertIsNone(d["modelo_fab"])

    def test_encapid_bate_com_o_serial_no_arquivo_real(self):
        # A prova que sustenta a chave. Se um firmware mudar isso, este
        # teste cai antes de o relatório sair com nome trocado.
        exemplo = (Path(__file__).resolve().parent / "exemplos"
                   / "meshmapper_repetidora.json")
        if not exemplo.exists():
            self.skipTest("exemplos/meshmapper_repetidora.json ausente")
        d = json.loads(exemplo.read_text(encoding="utf-8"))
        vistos = {}
        for p in d["points"]:
            for lst in p["wlanPeers"].values():
                for q in lst:
                    vistos[q["serialNumber"]] = q["encap"]
        self.assertGreater(len(vistos), 10)
        for ser, enc in vistos.items():
            self.assertTrue(ser.endswith(str(enc)),
                            f"encap {enc} nao e sufixo de {ser}")


class TestSlideDeMetodologia(unittest.TestCase):
    """Como o número saiu, antes de discuti-lo.

    Duas coisas não se adivinham olhando o mapa: de ONDE vem a cor (a
    melhor ERB/ERM do ponto, não o enlace que atendeu) e QUAL é a régua.
    Sem isso o leitor confere a cor contra a própria intuição.
    """

    EXEMPLO = Path(__file__).resolve().parent / "exemplos" / "meshmapper_exemplo.json"

    def setUp(self):
        import tempfile, sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        self.tmp = Path(tempfile.mkdtemp())
        feitos = sm.gerar([str(self.EXEMPLO)], str(self.tmp),
                          aviso=lambda t: None)
        from pptx import Presentation
        self.p = Presentation([f for f in feitos if f.suffix == ".pptx"][0])

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _slide(self, titulo):
        for s in self.p.slides:
            for sh in s.shapes:
                if sh.has_text_frame and sh.text_frame.text.strip().startswith(titulo):
                    return s
        return None

    def test_existe_e_vem_logo_apos_o_sumario(self):
        titulos = []
        for s in self.p.slides:
            t = [sh.text_frame.text.strip().split("\n")[0]
                 for sh in s.shapes
                 if sh.has_text_frame and sh.text_frame.text.strip()]
            titulos.append(t[0] if t else "")
        self.assertIn("Metodologia", titulos)
        self.assertEqual(titulos.index("Metodologia"),
                         titulos.index("Sumário") + 1)

    def test_declara_de_onde_vem_a_cor(self):
        s = self._slide("Metodologia")
        texto = " ".join(c.text for sh in s.shapes if sh.has_table
                         for r in sh.table.rows for c in r.cells)
        # A ficha diz QUAL enlace define o número, sem depender de uma
        # frase específica: o que não pode faltar é o critério.
        self.assertIn("ERB/ERM", texto)
        self.assertIn("maior intensidade", texto)

    def test_declara_o_que_nao_foi_medido(self):
        # Latência e perda ausentes precisam ser ditas, senão o leitor
        # supõe que foram medidas e deram bem.
        s = self._slide("Metodologia")
        texto = " ".join(c.text for sh in s.shapes if sh.has_table
                         for r in sh.table.rows for c in r.cells)
        self.assertIn("latência", texto.lower())
        self.assertIn("perda", texto.lower())

    def test_a_regua_mostra_as_cores_de_verdade(self):
        # As amostras de cor do slide têm de ser as MESMAS do raster e da
        # legenda do KMZ. Uma régua desenhada à mão divergiria na
        # primeira vez que as faixas mudassem.
        s = self._slide("Metodologia")
        cores = []
        for sh in s.shapes:
            try:
                if (sh.fill.type is not None
                        and sh.fill.fore_color.rgb is not None
                        and sh.width < 400000 and sh.height < 250000):
                    cores.append(str(sh.fill.fore_color.rgb).upper())
            except Exception:
                pass
        # Melhor em cima, como na legenda do mapa.
        self.assertEqual(cores,
                         [c.upper() for _, c in
                          reversed(rm.FAIXAS_KML["sinal"])])

    def test_ping_pong_saiu_dos_cartoes(self):
        for s in self.p.slides:
            for sh in s.shapes:
                if sh.has_text_frame:
                    self.assertNotIn("Ping-pong", sh.text_frame.text)

    def test_moldura_manda_ligar_pastas_que_existem_no_kmz(self):
        # A moldura dizia "camada: Rotas" (pasta extinta) e cortava o título
        # do slide para nomear a aba ("Noise Floor" no slide, "Ruído" no
        # Google Earth). Cada moldura tem de apontar a aba e a camada com o
        # nome exato do painel de camadas.
        import zipfile, re as _re
        from xml.etree import ElementTree as ET
        NS = "{http://www.opengis.net/kml/2.2}"
        pastas = {}
        for k in self.tmp.glob("*.kmz"):
            banda = "5.8 GHz" if "58GHz" in k.name else "2.4 GHz"
            raiz = ET.fromstring(zipfile.ZipFile(k).read("doc.kml"))
            for gr in raiz.find(NS + "Document").findall(NS + "Folder"):
                for f in gr.findall(NS + "Folder"):
                    sub = ([g.find(NS + "name").text for g in f.findall(NS + "Folder")]
                           + [g.find(NS + "name").text
                              for g in f.findall(NS + "GroundOverlay")])
                    pastas[(banda, f.find(NS + "name").text)] = sub
        molduras = 0
        for s in self.p.slides:
            for sh in s.shapes:
                if sh.has_text_frame and "COLAR AQUI" in sh.text_frame.text:
                    m = _re.search(r"aba: (.+?)\s+·\s+camada: (.+?)\s+·\s+(\S+ GHz)",
                                   sh.text_frame.text)
                    self.assertIsNotNone(m, sh.text_frame.text)
                    aba, camada, banda = m.groups()
                    self.assertIn((banda, aba), pastas,
                                  f"aba '{aba}' não existe no KMZ de {banda}")
                    self.assertTrue(any(n.startswith(camada)
                                        for n in pastas[(banda, aba)]),
                                    f"camada '{camada}' não existe em '{aba}'")
                    molduras += 1
        self.assertGreaterEqual(molduras, 3)

    def test_metodologia_cita_a_fonte_da_regua(self):
        s = self._slide("Metodologia")
        texto = " ".join(sh.text_frame.text for sh in s.shapes
                         if sh.has_text_frame)
        self.assertIn("MetaGeek", texto)
        self.assertIn("Rajant MeshMapper", texto)

    def test_barra_do_slide_e_a_regua_do_mapa(self):
        # A barra ao lado do print era um gradiente de 28 tons e escrevia
        # "requisito ≥ -75" com o requisito sendo > -75.
        s = self._slide("Intensidade de Sinal (RSSI)")
        self.assertIsNotNone(s)
        textos = [sh.text_frame.text for sh in s.shapes if sh.has_text_frame]
        self.assertIn("requisito > -75 dBm", textos)
        self.assertFalse([t for t in textos if "≥ -75" in t])
        cores = []
        for sh in s.shapes:
            try:
                if (sh.fill.type is not None and sh.height < 300000
                        and sh.fill.fore_color.rgb is not None):
                    cores.append(str(sh.fill.fore_color.rgb).upper())
            except Exception:
                pass
        rotulos = rm._faixas_rotuladas("sinal_cob")
        self.assertEqual([c for c in cores if c in {x[1] for x in rotulos}],
                         [c for _, c, _ in rotulos])
        for rng, _c, _k in rotulos:
            self.assertIn(rng, textos)


class TestSemCusto(unittest.TestCase):
    """O laudo não usa custo (pedido de 26/10/2026): nem o do caminho, nem
    o do enlace, nem a aba de enlaces bons pela régua de custo da Rajant.
    O TRACE fica só para saber por qual vizinho o rádio sai."""

    EXEMPLO = Path(__file__).resolve().parent / "exemplos" / "meshmapper_exemplo.json"

    def setUp(self):
        if not self.EXEMPLO.exists():
            self.skipTest("fixture do MeshMapper ausente")
        self.sv, self.am, self.pr = rm.ler_meshmapper(str(self.EXEMPLO))

    def _json(self, pontos, cfg=None):
        import tempfile, json as _j, os
        base = _j.load(open(self.EXEMPLO))
        base["points"] = pontos
        if cfg: base["configuration"].update(cfg)
        cam = os.path.join(tempfile.mkdtemp(), "data.json")
        _j.dump(base, open(cam, "w"))
        return cam

    def test_amostra_do_meshmapper_sem_custo(self):
        for a in self.am:
            self.assertFalse([k for k in a if "custo" in k or k.startswith("enl_")], a)
        for p in self.pr:
            self.assertFalse([k for k in p if "custo" in k], p)
        self.assertNotIn("limiares_mm", self.sv)

    def test_destino_do_trace_vai_para_o_laudo(self):
        import json as _j
        pts = _j.load(open(self.EXEMPLO))["points"]
        for p in pts:
            p["traceInfo"]["host"] = "10.188.96.11"
        sv, _, _ = rm.ler_meshmapper(self._json(pts))
        self.assertEqual(sv["destino_trace"], "10.188.96.11")

    def _gerar(self):
        import tempfile, sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        return sm.gerar([str(self.EXEMPLO)], str(tmp), aviso=lambda t: None)

    PROIBIDOS = ("custo", "enlaces bons", "enlace bom", "path cost", "hop cost")

    def _sem_proibido(self, texto, onde):
        baixo = texto.lower()
        for w in self.PROIBIDOS:
            self.assertNotIn(w, baixo, f"'{w}' em {onde}")

    def test_kmz_nao_fala_de_custo(self):
        import zipfile
        kmzs = [f for f in self._gerar() if f.suffix == ".kmz"]
        self.assertTrue(kmzs)
        for k in kmzs:
            z = zipfile.ZipFile(k)
            self._sem_proibido(z.read("doc.kml").decode("utf-8"), k.name)
            self.assertFalse([n for n in z.namelist()
                              if "custo" in n or "enl_" in n or "pino" in n], k.name)

    def test_ppt_nao_fala_de_custo(self):
        from pptx import Presentation
        pp = [f for f in self._gerar() if f.suffix == ".pptx"]
        self.assertTrue(pp)
        for k, s in enumerate(Presentation(pp[0]).slides, 1):
            for sh in s.shapes:
                if sh.has_text_frame:
                    self._sem_proibido(sh.text_frame.text, f"slide {k}")
                if getattr(sh, "has_table", False) and sh.has_table:
                    for lin in sh.table.rows:
                        for cel in lin.cells:
                            self._sem_proibido(cel.text, f"tabela do slide {k}")

    def test_excel_nao_fala_de_custo(self):
        import io as _io
        from openpyxl import load_workbook
        rm.cobertura_disponivel(self.am, self.pr)
        cfg = rm.configparser.ConfigParser(); rm.cfg_relatorio(cfg)
        dados, _ = rm.excel_do_meshmapper(self.sv, self.am, self.pr, cfg)
        wb = load_workbook(_io.BytesIO(dados))
        for ws in wb.worksheets:
            for lin in ws.iter_rows(values_only=True):
                for v in lin:
                    if isinstance(v, str):
                        self._sem_proibido(v, f"aba {ws.title}")

    def _por_grandeza(self):
        import io as _io
        from openpyxl import load_workbook
        rm.cobertura_disponivel(self.am, self.pr)
        cfg = rm.configparser.ConfigParser(); rm.cfg_relatorio(cfg)
        dados, _ = rm.excel_do_meshmapper(self.sv, self.am, self.pr, cfg)
        ws = load_workbook(_io.BytesIO(dados))["Por Grandeza"]
        return {r[0]: r for r in ws.iter_rows(min_row=5, values_only=True)
                if r and r[0]}

    def test_excel_mediana_nao_sai_mais_vazia(self):
        # A coluna lia `r.get("mediana")`, chave que o resumo não tinha.
        linhas = self._por_grandeza()
        self.assertIsNotNone(linhas["SNR"][3])

    def test_excel_nao_diz_nao_medido_para_o_que_foi_medido(self):
        # O ruído estava no mapa e a aba dizia "não medido, 0 amostras".
        linhas = self._por_grandeza()
        self.assertEqual(linhas["Ruído"][2], 8)
        self.assertNotEqual(linhas["Ruído"][3], "não medido")
        self.assertEqual(linhas["Latência"][3], "não medido")

    def test_balao_mostra_o_rssi_que_pinta_o_ponto(self):
        b = rm._balao_amostra({"radio": "CA-1", "sinal": -89.0,
                               "sinal_cob": -72.0, "servidor_cob": "ERM-09"})
        self.assertLess(b.index("melhor ERB/ERM: ERM-09"),
                        b.index("RSSI do enlace"))
        self.assertNotIn("custo", b.lower())


class TestDescartarParados(unittest.TestCase):
    """Uma leitura por parada (campo, 28/09/2026: "as leituras de
    equipamentos parados contaminam as análises")."""

    K = 1 / 111000.0

    def _l(self, radio, t, x_m, y_m=0.0, vel=None, **kw):
        return dict({"radio": radio, "ts": 1000.0 + t, "lat": y_m * self.K,
                     "lon": x_m * self.K, "vel": vel, "sinal": -60}, **kw)

    def test_carregadeira_parada_com_gps_oscilando_fica_com_uma(self):
        am = [self._l("PC-01", 10 * k, (k % 3) * 2.5, (k % 2) * 3, vel=0.4)
              for k in range(20)]
        fica, _, n = rm.descartar_parados(am)
        self.assertEqual((len(fica), n), (1, 19))
        self.assertIs(fica[0], am[0])        # a primeira, leitura real

    def test_caminhao_devagar_nao_perde_leitura(self):
        # 18 km/h, uma leitura por segundo: 5 m entre elas, e andando.
        am = [self._l("CA-1", k, 5.0 * k, vel=18.0) for k in range(20)]
        self.assertEqual(len(rm.descartar_parados(am)[0]), 20)

    def test_sem_velocidade_ela_sai_do_deslocamento(self):
        # MeshMapper não traz velocidade: 5 m/s pelo próprio deslocamento.
        andando = [self._l("CA-1", k, 5.0 * k) for k in range(20)]
        self.assertEqual(len(rm.descartar_parados(andando)[0]), 20)
        parado = [self._l("CA-1", k, 0.3 * (k % 2)) for k in range(20)]
        self.assertEqual(len(rm.descartar_parados(parado)[0]), 1)

    def test_voltar_ao_mesmo_lugar_depois_conta_de_novo(self):
        am = ([self._l("CA-1", 0, 0, vel=0)]
              + [self._l("CA-1", k, 15.0 * k, vel=40) for k in range(1, 8)]
              + [self._l("CA-1", 100, 0.5, vel=0)])
        fica, _, _ = rm.descartar_parados(am)
        self.assertEqual(len(fica), 9)

    def test_radios_diferentes_no_mesmo_lugar_nao_se_descartam(self):
        am = [self._l("CA-1", 0, 0, vel=0), self._l("CA-2", 1, 0, vel=0)]
        self.assertEqual(len(rm.descartar_parados(am)[0]), 2)

    def test_vizinhos_da_descartada_saem_e_os_outros_mudam_de_ponto(self):
        am = [self._l("CA-1", 0, 0, vel=0), self._l("CA-1", 10, 1, vel=0),
              self._l("CA-1", 20, 50, vel=30)]
        pr = [{"ponto": 1, "nome": "ERB-01"}, {"ponto": 2, "nome": "ERB-01"},
              {"ponto": 3, "nome": "ERM-02"}]
        fica, viz, n = rm.descartar_parados(am, pr)
        self.assertEqual(n, 1)
        self.assertEqual([(v["ponto"], v["nome"]) for v in viz],
                         [(1, "ERB-01"), (2, "ERM-02")])
        self.assertEqual(pr[2]["ponto"], 3)  # a lista de entrada não muda

    def test_balao_diz_a_unidade_certa_da_velocidade(self):
        # gpsSpeedKph: o balão dizia "m/s" num valor em km/h.
        fonte = inspect.getsource(rm._balao_amostra)
        self.assertIn('("vel", "Velocidade", "km/h", 1)', fonte)




class TestCalorPorFaixas(unittest.TestCase):
    """O mapa de calor no estilo do KMZ de referência (28/09/2026)."""

    K = 1 / 111000.0

    def _png(self, am, campo="sinal"):
        import io as _io, numpy as np
        from PIL import Image
        png, caixa, n = rm.calor_por_faixas(am, campo)
        return np.array(Image.open(_io.BytesIO(png)).convert("RGBA")), caixa

    def _px(self, img, caixa, lat, lon):
        n, s_, l, o = caixa
        return img[int((n - lat) / (n - s_) * (img.shape[0] - 1)),
                   int((lon - o) / (l - o) * (img.shape[1] - 1))]

    def test_trecho_entre_leituras_do_mesmo_veiculo_e_continuo(self):
        # Leituras a 100 m, mais que o dobro do raio: sem o trecho, o meio
        # ficava transparente e o mapa saía em contas soltas.
        am = [{"radio": "CA-1", "ts": 10.0 * k, "lat": 0.0,
               "lon": 100 * k * self.K, "sinal": -60} for k in range(6)]
        img, cx = self._png(am)
        meio = self._px(img, cx, 0.0, 150 * self.K)
        self.assertGreater(meio[3], 150)
        self.assertEqual(tuple(meio[:3]), (0x1E, 0x6B, 0x1E))   # a cor exata

    def test_buraco_de_medicao_fica_transparente(self):
        am = [{"radio": "CA-1", "ts": 10.0 * k, "lat": 0.0,
               "lon": 20 * k * self.K, "sinal": -60} for k in range(5)]
        am += [{"radio": "CA-1", "ts": 5000.0 + 10 * k, "lat": 0.0,
                "lon": (600 + 20 * k) * self.K, "sinal": -60} for k in range(5)]
        img, cx = self._png(am)
        self.assertLess(self._px(img, cx, 0.0, 340 * self.K)[3], 30)

    def test_empate_vai_para_a_faixa_pior(self):
        am = [{"radio": "CA-1", "ts": 0.0, "lat": 0.0, "lon": 0.0, "sinal": -60},
              {"radio": "CA-2", "ts": 0.0, "lat": 0.0, "lon": 0.0, "sinal": -85}]
        img, cx = self._png(am)
        self.assertEqual(tuple(self._px(img, cx, 0.0, 0.0)[:3]), (0xB7, 0x04, 0x04))
        # Na latência, menor é melhor: a pior é a do índice MAIOR.
        am = [{"radio": "CA-1", "ts": 0.0, "lat": 0.0, "lon": 0.0, "rtt": 15},
              {"radio": "CA-2", "ts": 0.0, "lat": 0.0, "lon": 0.0, "rtt": 300}]
        img, cx = self._png(am, "rtt")
        self.assertEqual(tuple(self._px(img, cx, 0.0, 0.0)[:3]), (0xE7, 0x4C, 0x3C))

    def test_so_leitura_sem_valor_fica_cinza(self):
        am = [{"radio": "CA-1", "ts": 0.0, "lat": 0.0, "lon": 0.0,
               "snr": None}]
        img, cx = self._png(am, "snr")
        px = self._px(img, cx, 0.0, 0.0)
        self.assertEqual(tuple(px[:3]), (0x80, 0x80, 0x80))
        self.assertLess(px[3], 200)            # mais transparente que o medido

    def test_erb_fica_fora_do_calor_e_vira_quadrado(self):
        import zipfile, io as _io
        am = [{"radio": "CA-1", "ts": 10.0 * k, "lat": -27.73, "banda": "5.8 GHz",
               "lon": -50.07 + 20 * k * self.K, "sinal": -60} for k in range(10)]
        am += [{"radio": "ERM-05", "ts": 0.0, "lat": -27.74, "lon": -50.05,
                "sinal": -85, "banda": "5.8 GHz", "servidor": "eth0udp1"}]
        dados, _ = rm.gerar_kml_survey({"nome": "t", "inicio": 0}, am,
                                       campos=["sinal"])
        doc = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        self.assertIn("<name>ERB/ERM (1)</name>", doc)
        self.assertIn("<name>ERM-05</name>", doc)
        self.assertIn("#fxB70404", doc)                 # cor da mediana
        self.assertIn("Sai por", doc)
        self.assertIn("10 leituras de 1 equipamentos", doc)

    def test_linha_do_requisito_na_fronteira_certa_da_legenda(self):
        # Legenda do RSSI, melhor em cima: ≥-60, -67..-61, -70..-68 e
        # -74..-71 atendem; a linha vem antes de -80..-75. No SNR: ≥30,
        # 25..29 e 21..24 atendem; a linha vem antes de 15..20.
        self.assertEqual(rm._requisito_entre("sinal_cob"), 4)
        self.assertEqual(rm._requisito_entre("snr"), 3)


class TestTrilhaConsolidada(unittest.TestCase):
    """Uma linha por caminho, não uma por veículo (campo, 26/09/2026: 29
    rádios nas mesmas estradas viravam uma faixa larga e salpicada)."""

    K = 1 / 111000.0       # ~1 m em grau, perto do equador

    def _veiculo(self, radio, lado_m, vals, passo_m=10.0, lat0=0.0, t0=0):
        return [{"radio": radio, "ts": t0 + k, "lat": lat0 + lado_m * self.K,
                 "lon": k * passo_m * self.K, "sinal": v}
                for k, v in enumerate(vals)]

    def test_dois_veiculos_na_mesma_pista_viram_uma_linha(self):
        am = (self._veiculo("CA-1", -3, [-60] * 30)
              + self._veiculo("CA-2", +4, [-60] * 30, t0=100))
        pecas, cadeias, soltas = rm.trilha_consolidada(
            am, "sinal", rm.FAIXAS_KML["sinal"])
        self.assertEqual(len(cadeias), 1)
        self.assertEqual(soltas, [])
        self.assertEqual([c for c, _, _ in pecas], ["1E6B1E"])
        # No meio da pista, não na de um nem na do outro.
        lat_m = [la / self.K for la, _ in cadeias[0]]
        self.assertTrue(all(-3 <= y <= 4 for y in lat_m), lat_m)
        self.assertTrue(all(-1 < y < 2.5 for y in lat_m[1:-1]), lat_m)

    def test_pistas_separadas_ficam_separadas(self):
        am = (self._veiculo("CA-1", 0, [-60] * 20)
              + self._veiculo("CA-2", 60, [-60] * 20, t0=100))
        _, cadeias, _ = rm.trilha_consolidada(am, "sinal", rm.FAIXAS_KML["sinal"])
        self.assertEqual(len(cadeias), 2)

    def test_mediana_do_lado_pior_e_sempre_uma_leitura_real(self):
        self.assertEqual(rm._valor_da_celula([-60, -80], "sinal"), -80)
        self.assertEqual(rm._valor_da_celula([-60, -70, -80], "sinal"), -70)
        self.assertEqual(rm._valor_da_celula([15, 300], "rtt"), 300)
        self.assertEqual(rm._valor_da_celula([None, -65, None], "sinal"), -65)
        self.assertIsNone(rm._valor_da_celula([None, None], "sinal"))

    def test_cores_de_dois_veiculos_no_mesmo_ponto_nao_se_salpicam(self):
        # Um bom e um ruim no mesmo lugar: antes, cada um pintava sua linha
        # e a de cima escondia a de baixo. Agora o trecho tem UMA cor, a
        # do lado pior do meio.
        am = (self._veiculo("CA-1", -2, [-60] * 20)
              + self._veiculo("CA-2", +2, [-78] * 20, t0=100))
        pecas, _, _ = rm.trilha_consolidada(am, "sinal", rm.FAIXAS_KML["sinal"])
        self.assertEqual({c for c, _, _ in pecas}, {"FF0000"})

    def test_veiculo_rapido_nao_cria_cruzamento_falso(self):
        # Um passa a cada 10 m, outro a cada 30 m pulando grupo: sem tirar
        # o atalho, cada pulo virava triângulo e o trecho se partia.
        am = (self._veiculo("CA-1", 0, [-60] * 40, passo_m=10)
              + self._veiculo("CA-2", 1, [-60] * 13, passo_m=30, t0=200))
        _, cadeias, _ = rm.trilha_consolidada(am, "sinal", rm.FAIXAS_KML["sinal"])
        self.assertEqual(len(cadeias), 1)

    def test_trecho_sem_nenhum_valor_fica_cinza_e_com_valor_nao(self):
        vals = [-60] * 10 + [None] * 10 + [-60] * 10
        am = self._veiculo("CA-1", 0, vals, passo_m=15)
        # Um segundo veículo mede o miolo: ali o trecho deixa de ser cinza.
        pecas, _, _ = rm.trilha_consolidada(am, "sinal", rm.FAIXAS_KML["sinal"])
        self.assertIn(rm.COR_SEM_VALOR, [c for c, _, _ in pecas])
        am2 = am + self._veiculo("CA-2", 1, [-60] * 30, passo_m=15, t0=300)
        pecas2, _, _ = rm.trilha_consolidada(am2, "sinal", rm.FAIXAS_KML["sinal"])
        self.assertNotIn(rm.COR_SEM_VALOR, [c for c, _, _ in pecas2])

    def test_buraco_de_medicao_nao_vira_reta(self):
        am = self._veiculo("CA-1", 0, [-60] * 10)
        am += [dict(a, ts=a["ts"] + 5000, lon=a["lon"] + 1000 * self.K)
               for a in self._veiculo("CA-1", 0, [-60] * 10)]
        _, cadeias, _ = rm.trilha_consolidada(am, "sinal", rm.FAIXAS_KML["sinal"])
        self.assertEqual(len(cadeias), 2)


class TestReguaOficial(unittest.TestCase):
    """A régua de cor de cada grandeza é rastreável a uma fonte, e a cor
    de uma leitura nunca discorda da contagem de reprovados.

    O rádio reporta dBm e dB INTEIROS. O valor exato de cada limite é,
    por isso, uma das leituras mais comuns — e é justamente ali que uma
    régua mal amarrada pinta de "atende" o que o Sumário conta como
    reprovado.
    """

    EXEMPLO = Path(__file__).resolve().parent / "exemplos" / "meshmapper_exemplo.json"


    def test_cinza_da_leitura_sem_valor_esta_na_legenda(self):
        # Campo, 26/09/2026: "o cinza aí é o quê?" — o mapa pintava cinza a
        # leitura sem valor e a legenda não dizia.
        am = []
        for k in range(6):
            am.append({"radio": "CA-1006", "ts": 1000 + k, "lat": -18.9 + k * 1e-4,
                       "lon": -43.4, "sinal": -60, "sinal_cob": -60,
                       "snr": 30 if k < 3 else None})
        dados, _ = rm.gerar_kml_survey({"nome": "t", "inicio": 1000, "fim": 1006},
                                       am, campos=["snr"])
        import zipfile, io
        doc = zipfile.ZipFile(io.BytesIO(dados)).read("doc.kml").decode()
        self.assertIn(f"#l{rm.COR_SEM_VALOR}", doc)
        self.assertIn("sem medição neste trecho", doc)
        import tempfile, os
        from unittest import mock as _m
        ditos = []
        orig = rm._legenda_de_faixas_png
        with tempfile.TemporaryDirectory() as d:
            with _m.patch("matplotlib.axes.Axes.text",
                          side_effect=lambda *a, **k: ditos.append(a[2])):
                orig(os.path.join(d, "l.png"), "snr")
        self.assertIn("sem medição neste trecho", ditos)
    def test_snr_subdivide_a_regua_oficial_da_rajant(self):
        # Os dois cortes do próprio MeshMapper (goodRSSI e greatRSSI no
        # data.json, em dB de SNR) continuam sendo fronteiras de faixa, e
        # acima do greatRSSI a cor é o verde que ele grava no doc.kml.
        # Entre eles e abaixo, os cortes da Cisco Meraki (10, 15, 25).
        if not self.EXEMPLO.exists():
            self.skipTest("fixture do MeshMapper ausente")
        import json as _json
        lim = _json.loads(self.EXEMPLO.read_text(encoding="utf-8"))["configuration"]
        lims = [l for l, _ in rm.FAIXAS_KML["snr"][:-1]]
        self.assertIn(lim["goodRSSI"], lims)
        self.assertIn(lim["greatRSSI"], lims)
        self.assertEqual(lims, [10, 15, lim["goodRSSI"], 25, lim["greatRSSI"]])
        self.assertEqual(rm.cor_da_leitura(lim["greatRSSI"], "snr"), "3EAD30")
        self.assertEqual(rm.cor_da_leitura(lim["greatRSSI"] - 1, "snr"), "DD9F17")
        self.assertEqual(rm.cor_da_leitura(lim["goodRSSI"] - 1, "snr"), "FF0000")
        self.assertEqual(len(rm.CLASSES_FAIXA["snr"]), len(rm.FAIXAS_KML["snr"]))

    def test_rssi_usa_os_cortes_da_convencao_e_o_do_requisito(self):
        lims = [l for l, _ in rm.FAIXAS_KML["sinal"][:-1]]
        self.assertEqual(lims, [-90, -85, -80, -75, -70, -67, -60])
        self.assertEqual(rm.FAIXAS_KML["sinal_cob"], rm.FAIXAS_KML["sinal"])
        self.assertEqual(len(rm.CLASSES_FAIXA["sinal"]), len(rm.FAIXAS_KML["sinal"]))

    def test_as_cores_sao_as_da_rajant(self):
        # Fora das cinco da Rajant, só os três tons das pontas, que o
        # comentário de FAIXAS_KML justifica. Cor nova exige justificar lá
        # e acrescentar aqui.
        rajant = {"FF0000", "F26A00", "3EAD30", "DD9F17", "B70404"}
        pontas = {"5C0000", "4A0E4E", "1E6B1E"}
        for campo in ("sinal", "sinal_cob", "snr", "ruido"):
            fora = {c for _, c in rm.FAIXAS_KML[campo]} - rajant - pontas
            self.assertFalse(fora, f"{campo}: cor sem origem {fora}")

    def test_snr_e_ruido_usam_cores_do_rssi(self):
        rssi = {c for _, c in rm.FAIXAS_KML["sinal"]}
        for campo in ("snr", "ruido"):
            self.assertLessEqual({c for _, c in rm.FAIXAS_KML[campo]}, rssi, campo)

    def _requisito(self, campo):
        return rm.limite_de(campo)

    def test_nenhuma_faixa_mistura_aprovado_e_reprovado(self):
        # A regra central: dentro de uma faixa, todo inteiro tem o MESMO
        # resultado no requisito. Assim a cor nunca contradiz o Sumário.
        for campo, faixa_de_valores in (("sinal", range(-110, -30)),
                                        ("sinal_cob", range(-110, -30)),
                                        ("snr", range(0, 60)),
                                        ("ruido", range(-120, -60))):
            op, lim = self._requisito(campo)[:2]
            por_faixa = {}
            for v in faixa_de_valores:
                k = rm._faixa_idx(v, rm.FAIXAS_KML[campo],
                                  rm.limites_na_faixa_de_baixo(campo))
                por_faixa.setdefault(k, set()).add(rm.atende(v, op, lim))
            misturadas = {k: r for k, r in por_faixa.items() if len(r) > 1}
            self.assertFalse(misturadas, f"{campo}: faixa com aprovado e "
                                         f"reprovado {misturadas}")

    def test_o_valor_exato_do_requisito_cai_no_vermelho(self):
        # RSSI > -75 e SNR > 20: o limite exato é reprovado.
        self.assertEqual(rm.cor_da_leitura(-75, "sinal_cob"), "FF0000")
        self.assertEqual(rm.cor_da_leitura(-74, "sinal_cob"), "F26A00")
        self.assertEqual(rm.cor_da_leitura(20, "snr"), "FF0000")
        self.assertEqual(rm.cor_da_leitura(21, "snr"), "F26A00")

    def test_nos_demais_limites_vale_a_convencao(self):
        # -67 é o mínimo de "muito bom" na MetaGeek: -67 é muito bom.
        # -90 já é inutilizável. SNR 30 é "great" na Rajant. As divisões
        # (-85, -60 e SNR 10, 15, 25) também são pisos da faixa de cima.
        self.assertEqual(rm.cor_da_leitura(-60, "sinal"), "1E6B1E")
        self.assertEqual(rm.cor_da_leitura(-61, "sinal"), "3EAD30")
        self.assertEqual(rm.cor_da_leitura(-67, "sinal"), "3EAD30")
        self.assertEqual(rm.cor_da_leitura(-68, "sinal"), "DD9F17")
        self.assertEqual(rm.cor_da_leitura(-70, "sinal"), "DD9F17")
        self.assertEqual(rm.cor_da_leitura(-80, "sinal"), "FF0000")
        self.assertEqual(rm.cor_da_leitura(-81, "sinal"), "B70404")
        self.assertEqual(rm.cor_da_leitura(-85, "sinal"), "B70404")
        self.assertEqual(rm.cor_da_leitura(-86, "sinal"), "5C0000")
        self.assertEqual(rm.cor_da_leitura(-89, "sinal"), "5C0000")
        self.assertEqual(rm.cor_da_leitura(-90, "sinal"), "4A0E4E")
        self.assertEqual(rm.cor_da_leitura(30, "snr"), "3EAD30")
        self.assertEqual(rm.cor_da_leitura(29, "snr"), "DD9F17")
        self.assertEqual(rm.cor_da_leitura(25, "snr"), "DD9F17")
        self.assertEqual(rm.cor_da_leitura(24, "snr"), "F26A00")
        self.assertEqual(rm.cor_da_leitura(15, "snr"), "FF0000")
        self.assertEqual(rm.cor_da_leitura(14, "snr"), "B70404")
        self.assertEqual(rm.cor_da_leitura(10, "snr"), "B70404")
        self.assertEqual(rm.cor_da_leitura(9, "snr"), "5C0000")

    def test_mudar_o_operador_muda_a_faixa_junto(self):
        # Se o requisito da Modular for >= 20, o SNR 20 passa a laranja —
        # exatamente como o MeshMapper pinta —, sem mexer em faixa nenhuma.
        orig = rm.REQUISITOS["snr"]
        rm.REQUISITOS["snr"] = (">=", 20.0, "dB", "SNR")
        try:
            self.assertEqual(rm.cor_da_leitura(20, "snr"), "F26A00")
            self.assertTrue(rm.atende(20, ">=", 20.0))
        finally:
            rm.REQUISITOS["snr"] = orig
        self.assertEqual(rm.cor_da_leitura(20, "snr"), "FF0000")

    def test_ruido_derivado_bate_com_a_regua_de_snr(self):
        # Sobre ruído N, um sinal de -75 (mínimo Modular) chega com
        # SNR = -75 - N. A cor do ruído tem de ser a cor desse SNR.
        for n in range(-120, -70):
            self.assertEqual(rm.cor_da_leitura(n, "ruido"),
                             rm.cor_da_leitura(-75 - n, "snr"), f"ruído {n}")

    def test_rotulo_diz_exatamente_quais_inteiros_a_faixa_tem(self):
        import re as _re
        for campo in ("sinal", "snr", "ruido"):
            faixas = rm.FAIXAS_KML[campo]
            baixo = rm.limites_na_faixa_de_baixo(campo)
            rot = rm._faixas_rotuladas(campo)

            def contem(txt, v):
                m = _re.fullmatch(r"(-?\d+) a (-?\d+)", txt)
                if m: return int(m.group(1)) <= v <= int(m.group(2))
                m = _re.fullmatch(r"(≤|≥) (-?\d+)", txt)
                if m: return v <= int(m.group(2)) if m.group(1) == "≤" \
                    else v >= int(m.group(2))
                return v == int(txt)

            for v in range(-130, 80):
                k = rm._faixa_idx(v, faixas, baixo)
                donos = [i for i, (r, _c, _k) in enumerate(rot) if contem(r, v)]
                self.assertEqual(donos, [k], f"{campo} {v}: rótulos {donos}, "
                                             f"cor da faixa {k}")

    def test_distribuicao_conta_com_a_mesma_regua(self):
        am = [{"sinal_cob": v} for v in (-75, -75, -74, -67, -90, -80)]
        rot, pct, _un = rm.distribuicao(am, "sinal_cob")
        self.assertEqual(rot, [r for r, _c, _k in
                               rm._faixas_rotuladas("sinal_cob")])
        # -90 | - | - | -80,-75,-75 | -74 | - | -67 | -
        self.assertEqual(pct, [16.7, 0.0, 0.0, 50.0, 16.7, 0.0, 16.7, 0.0])

    def test_legenda_cita_a_fonte(self):
        import tempfile, os
        for campo in ("sinal_cob", "snr", "ruido"):
            self.assertTrue(rm.FONTE_FAIXAS.get(campo), campo)
        cam = os.path.join(tempfile.mkdtemp(), "l.png")
        rm._legenda_de_faixas_png(cam, "sinal_cob")
        self.assertGreater(os.path.getsize(cam), 1000)


class TestCorBateComALegenda(unittest.TestCase):
    """A cor do raster tem de ser a MESMA da legenda, valor por valor.

    Antes o raster interpolava um gradiente contínuo de 256 tons entre
    `lo` e `hi`, enquanto a legenda do balão listava as faixas de
    `FAIXAS_KML`. As duas réguas não coincidem em ponto nenhum: um pixel
    de −78 dBm caía em 34% do gradiente e saía laranja, mas a legenda diz
    que −80 a −75 é vermelho. Quem conferisse cor contra legenda
    encontrava outra coisa — e num laudo de aprovação isso basta para
    invalidar a leitura.
    """

    def _pinta(self, campo, valores):
        import tempfile, os
        import numpy as np
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.image as mpimg
        v = np.array([valores], dtype=float)
        cam = os.path.join(tempfile.mkdtemp(), "t.png")
        rm._png_calor(v, np.ones_like(v), rm._cmap_rf(),
                      float(rm.ESCALAS[campo]["lo"]),
                      float(rm.ESCALAS[campo]["hi"]), cam,
                      faixas=rm.FAIXAS_KML[campo],
                      na_de_baixo=rm.limites_na_faixa_de_baixo(campo))
        img = mpimg.imread(cam)[::-1]
        return ["".join(f"{int(round(c * 255)):02X}" for c in img[0, j][:3])
                for j in range(len(valores))]

    def test_cada_faixa_de_rssi_sai_na_cor_da_legenda(self):
        vals = [-95.0, -85.0, -78.0, -72.0, -69.0, -62.0, -45.0]
        obtido = self._pinta("sinal", vals)
        for v, cor in zip(vals, obtido):
            esperado = rm.cor_da_leitura(v, "sinal")
            self.assertEqual(cor.upper(), esperado.upper(),
                             f"{v:g} dBm saiu {cor}, legenda diz {esperado}")

    def test_vale_para_as_grandezas_de_sentido_invertido(self):
        # Ruído: quanto MAIS NEGATIVO, melhor. Se o degrau usasse o
        # sentido errado, o mapa sairia espelhado.
        for campo, vals in (("ruido", [-110.0, -100.0, -90.0, -60.0]),
                            ("snr", [5.0, 18.0, 22.0, 28.0, 35.0, 50.0])):
            for v, cor in zip(vals, self._pinta(campo, vals)):
                esperado = rm.cor_da_leitura(v, campo)
                self.assertEqual(cor.upper(), esperado.upper(),
                                 f"{campo} {v:g} saiu {cor}, "
                                 f"legenda diz {esperado}")

    def test_o_valor_exato_de_cada_limite_concorda(self):
        # O rádio reporta inteiro: o valor exato de cada limite é comum. O
        # raster tem de pôr cada um na MESMA faixa da linha e da legenda,
        # senão a borda de cada faixa vira uma linha de cor errada.
        for campo in ("sinal", "sinal_cob", "snr", "ruido", "rtt",
                      "perda", "interf"):
            lims = [float(l) for l, _ in rm.FAIXAS_KML[campo][:-1]]
            for v, cor in zip(lims, self._pinta(campo, lims)):
                self.assertEqual(cor.upper(), rm.cor_da_leitura(v, campo),
                                 f"{campo}: limite {v:g} divergiu")

    def test_sem_medicao_fica_transparente(self):
        import numpy as np, tempfile, os
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.image as mpimg
        v = np.array([[-70.0, np.nan]])
        alfa = np.array([[1.0, 1.0]])
        cam = os.path.join(tempfile.mkdtemp(), "t.png")
        rm._png_calor(v, alfa, rm._cmap_rf(), -90.0, -55.0, cam,
                      faixas=rm.FAIXAS_KML["sinal"])
        img = mpimg.imread(cam)[::-1]
        self.assertGreater(img[0, 0][3], 0.9)
        self.assertLess(img[0, 1][3], 0.01, "pixel sem medição ficou opaco")

    def test_o_kmz_real_usa_os_degraus(self):
        # A prova de ponta a ponta: o raster dentro do arquivo só pode ter
        # as cores da tabela, e mais nenhuma.
        import tempfile, shutil, zipfile, io as _io
        import numpy as np
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.image as mpimg
        am = [{"radio": "CA-1", "ts": 100.0 + i,
               "lat": -18.90 + i * 0.0004, "lon": -43.43,
               "sinal": -60.0 - i * 1.5, "banda": "5.8 GHz"}
              for i in range(24)]
        sv = {"nome": "t", "inicio": 100.0, "fim": 124.0}
        dados, _ = rm.gerar_kml_survey(sv, am, campos=["sinal"])
        z = zipfile.ZipFile(_io.BytesIO(dados))
        png = [n for n in z.namelist() if "calor_" in n][0]
        img = mpimg.imread(_io.BytesIO(z.read(png)))
        vis = img[img[..., 3] > 0.5][:, :3]
        self.assertGreater(len(vis), 100, "raster saiu vazio")
        achadas = {tuple(np.round(c * 255).astype(int)) for c in vis}
        paleta = {tuple(int(cor[i:i+2], 16) for i in (0, 2, 4))
                  for _, cor in rm.FAIXAS_KML["sinal"]}
        fora = achadas - paleta
        self.assertFalse(fora, f"cores fora da legenda no raster: "
                               f"{sorted(fora)[:6]}")


class TestLaudoDeTrajeto(unittest.TestCase):
    """O laudo que se usa todo dia, e só ele.

    RSSI, SNR e ruído por banda, coloridos pela MELHOR ERB/ERM visível em
    cada ponto. Latência, perda e interferência não saem porque o
    MeshMapper não as mede — e página vazia com escala e requisito lê-se
    como "medi e deu tudo fora", que é o oposto.

    As abas de vizinhança respondem outra pergunta; misturadas com estas,
    confundem. Ficaram atrás de [relatorio] vizinhanca, desligada.
    """

    EXEMPLO = Path(__file__).resolve().parent / "exemplos" / "meshmapper_exemplo.json"

    def _gerar(self, destino, cfg=None):
        import sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        from unittest import mock
        if cfg is None:
            return sm.gerar([str(self.EXEMPLO)], str(destino),
                            aviso=lambda t: None)
        with mock.patch.object(rm, "carregar_config", lambda *a, **k: cfg):
            return sm.gerar([str(self.EXEMPLO)], str(destino),
                            aviso=lambda t: None)

    def test_um_kmz_por_banda(self):
        # 2,4 e 5,8 GHz sao malhas diferentes no mesmo terreno: num
        # arquivo so, a banda boa tapa a ruim e o mapa deixa de dizer qual
        # das duas esta servindo.
        import tempfile, shutil
        _sv, am, _pr = rm.ler_meshmapper(str(self.EXEMPLO))
        bandas = sorted({rm._norm_banda(a.get("banda")) for a in am
                         if a.get("banda")})
        self.assertTrue(bandas, "o exemplo perdeu a banda")
        tmp = Path(tempfile.mkdtemp())
        try:
            nomes = [f.name for f in self._gerar(tmp) if f.suffix == ".kmz"]
            self.assertEqual(len(nomes), len(bandas),
                             f"{len(bandas)} banda(s), {len(nomes)} arquivo(s)")
            for b in bandas:
                suf = b.replace(" ", "").replace(".", "")
                self.assertTrue(any(suf in n for n in nomes),
                                f"{b} sem arquivo proprio: {nomes}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_duas_bandas_dao_dois_arquivos(self):
        # A regra com as duas bandas presentes, que o exemplo de 8 pontos
        # nao tem: sem isso o teste acima passaria com um arquivo so.
        import tempfile, shutil
        am = [{"radio": "CA-1", "ts": 100.0 + i,
               "lat": -18.90 + i * 0.0004, "lon": -43.43,
               "sinal": -70.0, "snr": 25.0,
               "banda": "2.4 GHz" if i % 2 else "5.8 GHz"}
              for i in range(20)]
        sv = {"nome": "t", "inicio": 100.0, "fim": 120.0}
        tmp = Path(tempfile.mkdtemp())
        try:
            import sys as _s
            _s.path.insert(0, str(Path(__file__).resolve().parent))
            import survey_meshmapper as sm
            feitos = sm._kmz_por_banda(sv, am, [], tmp, None, ["sinal"],
                                       lambda t: None)
            nomes = [f.name for f in feitos]
            self.assertEqual(len(nomes), 2, nomes)
            self.assertTrue(any("24GHz" in n for n in nomes), nomes)
            self.assertTrue(any("58GHz" in n for n in nomes), nomes)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_cor_vem_da_melhor_erb_ou_erm_do_ponto(self):
        # UMA aba de RSSI, e ela é a do melhor ERB/ERM do ponto. Havia
        # duas — "Cobertura disponível" e "RSSI" —, a mesma grandeza em
        # dBm por dois critérios, e quem abria não sabia qual valia.
        import tempfile, shutil, zipfile
        tmp = Path(tempfile.mkdtemp())
        try:
            kmz = [f for f in self._gerar(tmp) if f.suffix == ".kmz"][0]
            kml = zipfile.ZipFile(kmz).read("doc.kml").decode()
            # O rótulo sai de ESCALAS: afirmá-lo literal aqui envelheceria
            # na primeira vez que ele mudasse.
            rot = rm.ESCALAS["sinal_cob"]["rot"]
            self.assertIn("ERB/ERM", rot,
                          "o rótulo parou de dizer de onde vem o número")
            self.assertIn(f"<name>{rot}</name>", kml)
            self.assertNotIn("<name>Cobertura disponível</name>", kml,
                             "a aba redundante voltou")
            # É a primeira: é a pergunta do laudo.
            i = kml.index(f"<name>{rot}</name>")
            for outra in ("SNR", "Ruído"):
                j = kml.find(f"<name>{outra}</name>")
                if j > -1:
                    self.assertLess(i, j, f"{outra} veio antes do RSSI")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_zonas_problema_sairam_do_laudo(self):
        # Elas sugeriam coordenada para avaliar rádio, que é decisão de
        # projeto de RF e não conclusão de medição.
        import tempfile, shutil, zipfile
        from pptx import Presentation
        tmp = Path(tempfile.mkdtemp())
        try:
            feitos = self._gerar(tmp)
            for kmz in (f for f in feitos if f.suffix == ".kmz"):
                kml = zipfile.ZipFile(kmz).read("doc.kml").decode()
                self.assertNotIn("ZONAS-PROBLEMA", kml)
            p = Presentation([f for f in feitos if f.suffix == ".pptx"][0])
            for s in p.slides:
                for sh in s.shapes:
                    if sh.has_text_frame:
                        self.assertNotIn("Zonas-Problema", sh.text_frame.text)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_deck_termina_com_diagnostico_e_conclusoes_em_branco(self):
        # O deck entrega o que foi MEDIDO; a leitura daquilo é de quem
        # conhece a operação. As páginas entram estruturadas e vazias.
        import tempfile, shutil
        from pptx import Presentation
        tmp = Path(tempfile.mkdtemp())
        try:
            p = Presentation([f for f in self._gerar(tmp)
                              if f.suffix == ".pptx"][0])
            tit = []
            for s in p.slides:
                t = [sh.text_frame.text.strip().split("\n")[0]
                     for sh in s.shapes
                     if sh.has_text_frame and sh.text_frame.text.strip()]
                tit.append(t[0] if t else "")
            self.assertEqual(tit[-2:], ["Diagnóstico", "Conclusões e Ações"])
            # A tabela de ações tem de sair VAZIA: preenchida por mim
            # seria conclusão inventada.
            s = list(p.slides)[-1]
            tab = [sh.table for sh in s.shapes if sh.has_table][0]
            corpo = [[c.text for c in r.cells] for r in list(tab.rows)[1:]]
            self.assertTrue(corpo, "tabela de ações não foi criada")
            for lin in corpo:
                self.assertEqual([c for c in lin[1:] if c.strip()], [],
                                 f"linha veio preenchida: {lin}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_sem_vizinhanca_no_laudo_padrao(self):
        import tempfile, shutil, zipfile
        from openpyxl import load_workbook
        tmp = Path(tempfile.mkdtemp())
        try:
            feitos = self._gerar(tmp)
            nomes = [f.name for f in feitos]
            self.assertFalse(any(n.startswith("Vizinhanca_") for n in nomes),
                             nomes)
            xls = [f for f in feitos if f.suffix == ".xlsx"][0]
            abas = load_workbook(xls).sheetnames
            for proibida in ("Censo de Vizinhos", "Por Repetidora", "Vizinhos"):
                self.assertNotIn(proibida, abas)
            for kmz in (f for f in feitos if f.suffix == ".kmz"):
                kml = zipfile.ZipFile(kmz).read("doc.kml").decode()
                self.assertNotIn("Por repetidora", kml)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_latencia_e_perda_nao_viram_pagina_vazia(self):
        # O MeshMapper nao mede. Pagina com escala e grafico vazio le-se
        # como "medi e deu tudo fora".
        import tempfile, shutil, zipfile
        tmp = Path(tempfile.mkdtemp())
        try:
            for kmz in (f for f in self._gerar(tmp) if f.suffix == ".kmz"):
                kml = zipfile.ZipFile(kmz).read("doc.kml").decode()
                for ausente in ("Latência", "Packet Loss", "Interferência"):
                    self.assertNotIn(f"<name>{ausente}", kml)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_chave_devolve_a_vizinhanca(self):
        import tempfile, shutil, configparser
        from openpyxl import load_workbook
        tmp = Path(tempfile.mkdtemp())
        try:
            cfg = rm.cfg_relatorio(configparser.ConfigParser())
            cfg.set("relatorio", "vizinhanca", "true")
            xls = [f for f in self._gerar(tmp, cfg) if f.suffix == ".xlsx"][0]
            self.assertIn("Censo de Vizinhos", load_workbook(xls).sheetnames)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestPegadaPorRepetidora(unittest.TestCase):
    """A pegada MEDIDA de cada ERB/ERM.

    A camada de cobertura disponível mistura as repetidoras — ela é o
    MELHOR vizinho de cada ponto. Não dá para perguntar "até onde a
    ERM-28 alcança". Esta responde, e sem estimar nada: a posição é a do
    veículo e o sinal é o dele para aquela repetidora, da mesma leitura.
    """

    def _dados(self, n=12):
        am = [{"radio": "CA-1", "ts": 100.0 + i, "lat": -18.90 + i * 0.0005,
               "lon": -43.43, "sinal": -88.0, "banda": "5.8 GHz"}
              for i in range(n)]
        pr = []
        for i in range(1, n + 1):
            pr.append({"movel": "CA-1", "ponto": i, "nome": "ERB-07",
                       "sinal": -70.0 - i, "snr": 30.0, "custo": 5000.0,
                       "banda": "5.8 GHz", "canal": 157})
            pr.append({"movel": "CA-1", "ponto": i, "nome": "CA-9",
                       "sinal": -50.0, "snr": 40.0, "custo": 900.0,
                       "banda": "2.4 GHz", "canal": 6})
        return am, pr

    def test_so_infraestrutura_ganha_pegada(self):
        # Caminhão dá sinal ótimo e vai embora: não caracteriza cobertura.
        d = rm.amostras_por_repetidora(*self._dados())
        self.assertIn("ERB-07", d)
        self.assertNotIn("CA-9", d)

    def test_posicao_e_do_veiculo_e_sinal_e_do_enlace(self):
        am, pr = self._dados()
        d = rm.amostras_por_repetidora(am, pr)
        prim = d["ERB-07"][0]
        self.assertEqual(prim["lat"], am[0]["lat"])
        self.assertEqual(prim["lon"], am[0]["lon"])
        self.assertEqual(prim["sinal"], -71.0)       # o do vizinho
        self.assertEqual(prim["radio"], "CA-1")      # quem mediu

    def test_repetidora_pouco_ouvida_nao_vira_mapa(self):
        # Poucos pontos viram bolha solta, que se lê como "medi esta
        # área" onde o certo é "passei perto uma vez".
        am, pr = self._dados()
        pr = [p for p in pr if p["nome"] != "ERB-07" or p["ponto"] <= 3]
        self.assertNotIn("ERB-07", rm.amostras_por_repetidora(am, pr))
        self.assertIn("ERB-07",
                      rm.amostras_por_repetidora(am, pr, min_pontos=3))

    def test_duas_bandas_no_mesmo_ponto_contam_uma_vez(self):
        # A mesma repetidora em 2.4 e 5.8 GHz é UM equipamento. Fica o
        # melhor do ponto; somar os dois contaria em dobro.
        #
        # Testa NAS DUAS ORDENS de propósito: guardando por ponto num
        # dicionário, o último a chegar vence sozinho. Com o pior vindo
        # depois, um teste de ordem única passa mesmo sem a regra — foi
        # o que aconteceu, e o mutante sobreviveu.
        for pior_primeiro in (True, False):
            am, pr = self._dados()
            extra = {"movel": "CA-1", "ponto": 1, "nome": "ERB-07",
                     "sinal": -60.0, "snr": 35.0, "custo": 4000.0,
                     "banda": "2.4 GHz", "canal": 6}
            if pior_primeiro:
                pr.append(extra)                      # -71 e depois -60
            else:
                # -60 antes do -71 do _dados(): só a regra segura o melhor
                pr.insert(0, extra)
            d = rm.amostras_por_repetidora(am, pr)
            do_ponto1 = [a for a in d["ERB-07"] if a["ts"] == 100.0]
            self.assertEqual(len(do_ponto1), 1,
                             f"contou em dobro (pior_primeiro={pior_primeiro})")
            self.assertEqual(do_ponto1[0]["sinal"], -60.0,
                             f"nao ficou o melhor (pior_primeiro={pior_primeiro})")

    def test_vizinho_sem_amostra_correspondente_e_ignorado(self):
        am, pr = self._dados()
        pr.append({"movel": "CA-1", "ponto": 999, "nome": "ERB-07",
                   "sinal": -40.0, "snr": 45.0, "custo": 10.0})
        d = rm.amostras_por_repetidora(am, pr)
        self.assertNotIn(-40.0, [a["sinal"] for a in d["ERB-07"]])

    def test_kmz_ganha_uma_pasta_por_repetidora(self):
        import zipfile, io as _io
        am, pr = self._dados(20)
        sv = {"nome": "t", "inicio": 100.0, "fim": 120.0}
        dados, _ = rm.gerar_kml_survey(sv, am, campos=["sinal"], peers=pr)
        kml = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        self.assertIn("Por repetidora", kml)
        self.assertIn("ERB-07", kml)

    def test_sem_peers_o_kmz_sai_como_antes(self):
        # A sondagem por API devolve só o enlace que atendeu; sem a
        # vizinhança não há o que desenhar, e inventar pasta vazia seria
        # pior que não ter.
        import zipfile, io as _io
        am, _ = self._dados(20)
        sv = {"nome": "t", "inicio": 100.0, "fim": 120.0}
        dados, _n = rm.gerar_kml_survey(sv, am, campos=["sinal"])
        kml = zipfile.ZipFile(_io.BytesIO(dados)).read("doc.kml").decode()
        self.assertNotIn("Por repetidora", kml)

    def test_cada_repetidora_tem_seu_proprio_raster(self):
        # Todos os rasters se chamariam calor_sinal.png e um
        # sobrescreveria o outro dentro do zip: sobraria um mapa só,
        # repetido em todas as pastas.
        import zipfile, io as _io
        am = [{"radio": "CA-1", "ts": 100.0 + i, "lat": -18.90 + i * 0.0005,
               "lon": -43.43, "sinal": -88.0, "banda": "5.8 GHz"}
              for i in range(20)]
        pr = []
        for i in range(1, 21):
            pr.append({"movel": "CA-1", "ponto": i, "nome": "ERB-07",
                       "sinal": -60.0, "snr": 30.0, "banda": "5.8 GHz"})
            pr.append({"movel": "CA-1", "ponto": i, "nome": "ERB-02",
                       "sinal": -80.0, "snr": 18.0, "banda": "5.8 GHz"})
        sv = {"nome": "t", "inicio": 100.0, "fim": 120.0}
        dados, _ = rm.gerar_kml_survey(sv, am, campos=["sinal"], peers=pr)
        z = zipfile.ZipFile(_io.BytesIO(dados))
        pngs = [n for n in z.namelist() if "calor_sinal_" in n]
        self.assertEqual(len(pngs), len(set(pngs)))
        self.assertGreaterEqual(len(pngs), 2, f"rasters colidiram: {pngs}")
        # -60 dBm e -80 dBm caem em cores diferentes da escala: se as
        # imagens saírem iguais, o sufixo voltou a colidir.
        self.assertNotEqual(z.read(pngs[0]), z.read(pngs[1]))

    def test_planilha_ganha_a_aba(self):
        import io as _io
        from openpyxl import load_workbook
        am, pr = self._dados(12)
        sv = {"nome": "t", "movel": "CA-1", "inicio": 100.0, "fim": 112.0}
        # Recurso OPCIONAL desde que o laudo do dia a dia foi enxugado:
        # sem a chave, as abas de vizinhanca nao entram.
        import configparser
        cfg = rm.cfg_relatorio(configparser.ConfigParser())
        cfg.set("relatorio", "vizinhanca", "true")
        dados, _ = rm.excel_do_meshmapper(sv, am, pr, cfg)
        wb = load_workbook(_io.BytesIO(dados))
        self.assertIn("Por Repetidora", wb.sheetnames)
        ws = wb["Por Repetidora"]
        linhas = [r[0] for r in ws.iter_rows(min_row=5, max_col=1,
                                             values_only=True) if r[0]]
        self.assertIn("ERB-07", linhas)
        self.assertNotIn("CA-9", linhas)


def _rajant_falsa(frota, t0, latencia=0.0, gps_hz=10.0):
    """Fábrica de BreadCrumb falso para testar coleta sem rádio.

    `frota`: {ip: (nome, vel_kmh ou None para sem GPS, rumo_graus)}.
    A posição avança com o tempo real, e `gpsTime` só anda a `gps_hz` —
    é assim que se reproduz o piso do módulo, que é o que separa
    "medi aqui" de "medi com a posição de antes".
    """
    import math, time as _t

    def _nmea(v, casas):
        h = ("S" if v < 0 else "N") if casas == 2 else ("W" if v < 0 else "E")
        v = abs(v); d = int(v)
        return f"{d:0{casas}d}{(v - d) * 60:07.4f}{h}"

    def _state(ip):
        nome, vel, rumo = frota[ip]
        if vel is None:
            g = ""
        else:
            dt = _t.time() - t0[0]
            d = (vel / 3.6) * dt
            lat = -18.894 + (d * math.cos(math.radians(rumo))) / 111320.0
            lon = -43.431 + ((d * math.sin(math.radians(rumo)))
                             / (111320.0 * math.cos(math.radians(18.9))))
            gt = 143025.0 + int(dt * gps_hz) / gps_hz
            g = (f'gps {{\n  gpsSwitch {{\n    enabled: true\n  }}\n'
                 f'  gpsPos {{\n    gpsTime: {gt}\n'
                 f'    gpsLat: "{_nmea(lat, 2)}"\n'
                 f'    gpsLong: "{_nmea(lon, 3)}"\n'
                 f'    gpsQuality: 1.0\n    gpsSatsInView: 11\n  }}\n'
                 f'  gpsVel {{\n    gpsSpeedKph: {vel}\n  }}\n}}\n')
        ps = ""
        for oip, (on, _v, _r) in frota.items():
            if oip == ip: continue
            sig = -60 - (abs(hash(ip + oip)) % 35)
            ps += (f'  peer {{\n    ipv4Address: "{oip}"\n'
                   f'    signal: {sig}\n    rssi: {max(5, sig + 100)}\n'
                   f'    cost: 5000\n    rate: 650\n'
                   f'    encapId: {90000 + abs(hash(oip)) % 9999}\n  }}\n')
        return (f'configuration {{\n  saved {{\n    general {{\n'
                f'      name: "{nome}"\n    }}\n  }}\n}}\n'
                f'{g}wireless {{\n  name: "wlan0"\n  channel: 157\n'
                f'  noise: -95\n{ps}}}\n')

    class FakeBC:
        def __init__(self, host, port=None, role=None, password=None):
            self.h = host
        def reachable(self):   return self.h in frota
        def authenticate(self): return True
        def get_state(self, *a, **k):
            # `latencia` pode ser por IP: é assim que se reproduz o rádio
            # lento, atrás de bancada, no meio de uma frota que responde.
            lat_ = (latencia.get(self.h, 0.0) if isinstance(latencia, dict)
                    else latencia)
            if lat_: _t.sleep(lat_)
            return _state(self.h)
    return FakeBC


def _carregar_bcapi_real():
    """A rajant-api DE VERDADE, se instalada, carregada ao lado do stub.

    O resto da suíte roda com o stub do topo deste arquivo (sem rede, sem
    biblioteca). Os testes do protocolo precisam das mensagens reais —
    Message_pb2, Common_pb2, State_pb2 — e as trocam de lugar só enquanto
    rodam. Sem a biblioteca na máquina, são pulados.
    """
    import importlib
    stub = sys.modules.pop('rajant_api', None)
    try:
        real = importlib.import_module('rajant_api')
        for sub in ('Message_pb2', 'Common_pb2', 'State_pb2'):
            importlib.import_module('rajant_api.' + sub)
        return real
    except Exception:
        for k in [k for k in sys.modules if k.startswith('rajant_api')]:
            sys.modules.pop(k, None)
        return None
    finally:
        if stub is not None:
            sys.modules['rajant_api'] = stub


_BCAPI_REAL = _carregar_bcapi_real()


def _tem_bcapi():
    return _BCAPI_REAL is not None


class _ComBCAPIReal:
    """Põe a rajant-api real no lugar do stub durante o teste."""

    def setUp(self):
        self._stub = sys.modules.get('rajant_api')
        sys.modules['rajant_api'] = _BCAPI_REAL
        self._modo = dict(rm._BC_MODO)
        rm._BC_MODO.update({"direto": None, "filtro": None,
                            "falhas_direto": 0})

    def tearDown(self):
        sys.modules['rajant_api'] = self._stub
        rm._BC_MODO.clear(); rm._BC_MODO.update(self._modo)


SAIDA_IPERF_TCP = """Connecting to host 10.188.96.30, port 5201
[  5] local 10.188.99.6 port 41234 connected to 10.188.96.30 port 5201
[ ID] Interval           Transfer     Bitrate         Retr  Cwnd
[  5]   0.00-1.00   sec  2.50 MBytes  21.0 Mbits/sec    0    120 KBytes
- - - - - - - - - - - - - - - - - - - - - - - - -
[ ID] Interval           Transfer     Bitrate         Retr
[  5]   0.00-5.00   sec  12.5 MBytes  21.0 Mbits/sec    3             sender
[  5]   0.00-5.03   sec  12.3 MBytes  20.5 Mbits/sec                  receiver

iperf Done.
"""


class _RadioBCAPI:
    """Rádio falso que fala o protocolo REAL da BCAPI.

    Mensagens da própria rajant-api (Message_pb2), cabeçalho de 8 bytes
    `>ibbbb` e corpo em deflate cru — o enquadramento do código da
    biblioteca. A resposta sai em PEDAÇOS pequenos, como pelo TLS: é o que
    quebra o `recv(65535)` único da biblioteca e o que a leitura inteira
    tem de aguentar.

    `filtro_ok`: entende stateFilterPath no formato "gps". `recusa`: texto
    do FAILURE ao TRACE. `fragmentos`: em quantas partes vem a saída.

    Por padrão responde ao TRACE como o rádio 10.188.99.4 respondeu em
    campo: TEXTO do `imtrace` em gzip, sem `compression` nem `content`, e
    só depois de algumas respostas FAILED/UNAVAILABLE (`prontos_apos`).
    `formato="proto"` devolve a mensagem `Trace` binária do Common.proto.
    """

    def __init__(self, nome="CA-1006", peers=3, filtro_ok=True, recusa=None,
                 fragmentos=2, pedaco=700, custo=17952, salto=17951,
                 saida="ERM-08 PTP CAM", atraso=0.0, formato="texto",
                 prontos_apos=3, encap=128433, sem_custo=False,
                 senha="", papel="CO", motivo_recusa="authentication failed",
                 ocupado=0, mudo_no_login=None, parado=False,
                 destino_saida="10.188.96.11", id_saida=None,
                 saida_iperf=None, recusa_iperf=None, lat_nmea="1853.6443S"):
        self.nome, self.n_peers, self.filtro_ok = nome, peers, filtro_ok
        self.recusa, self.fragmentos, self.pedaco = recusa, fragmentos, pedaco
        self.custo, self.salto, self.saida = custo, salto, saida
        # Intervalo entre pedaços: pelo TLS os registros chegam espaçados.
        # Sem ele, o buffer do socket já tinha a mensagem inteira e um recv
        # único a pegava — o teste passava até com a leitura da biblioteca.
        self.atraso = atraso
        self.formato, self.prontos_apos, self.encap = formato, prontos_apos, encap
        # Rádio cuja saída não traz caminho com custo (o formato real de
        # "sem rota" em texto ainda não foi visto em campo).
        self.sem_custo = sem_custo
        # Login: o rádio só aceita este papel com esta senha, conferindo o
        # sha384(senha + desafio) como o firmware.
        self.senha, self.papel, self.motivo_recusa = senha, papel, motivo_recusa
        self.logins = []                # (papel pedido, aceito?)
        # Quantos runTask respondem "task TRACE is already running" antes
        # de aceitar (-1: sempre) — o texto exato do campo.
        self.ocupado = ocupado
        # "desafio": conecta e não manda o desafio. "agente": cala diante de
        # um login com userAgent (o da biblioteca não manda) — o caso de o
        # login desta ferramenta ter defeito e o da biblioteca não.
        self.mudo_no_login = mudo_no_login
        self.parado = parado            # velocidade 0, posição fixa
        # A saída que o rádio devolve pode ser a de um TRACE de outro
        # cliente (MeshMapper, BC|Commander): outro destino, outra tarefa.
        self.destino_saida, self.id_saida = destino_saida, id_saida
        # IPERF3: a saída de texto do iperf3 e, se dado, o motivo da recusa.
        self.saida_iperf = saida_iperf if saida_iperf is not None else SAIDA_IPERF_TCP
        self.lat_nmea = lat_nmea        # posição do rádio (a longitude é fixa)
        self.recusa_iperf = recusa_iperf
        self.conexoes = []              # o lado do rádio, para ver se fechou
        self.pedidos = []
        self._pos = 0

    def conectar(self, login=False):
        """`login=True`: a conexão começa pelo desafio, como no rádio."""
        import socket, threading
        a, b = socket.socketpair()
        a.settimeout(5)
        self.conexoes.append(b)
        threading.Thread(target=self._servir, args=(b, login),
                         daemon=True).start()
        return a

    def _login(self, sock):
        """Desafio → resposta → authResult. False: recusado; None: calado."""
        import os as _os, hashlib, struct, zlib
        from rajant_api import Message_pb2, Common_pb2
        if self.mudo_no_login == "desafio":
            return None
        desafio = _os.urandom(32)
        ini = Message_pb2.BCMessage(); ini.sequenceNumber = 0
        ini.auth.action = ini.auth.LOGIN
        ini.auth.challengeOrResponse = desafio
        ini.auth.serial = "ME4-2450R-96692"      # string, como o do campo
        self._enviar(sock, ini)
        cab = rm._bc_ler_exato(sock, 8)
        n, flag = struct.unpack(">ibbbb", cab)[:2]
        corpo = rm._bc_ler_exato(sock, n)
        if flag == 2:
            corpo = zlib.decompress(corpo, -15)
        m = Message_pb2.BCMessage(); m.ParseFromString(corpo)
        if self.mudo_no_login == "agente" and m.auth.userAgent:
            return None
        certo = hashlib.sha384(
            (self.senha + desafio.decode("latin1")).encode("latin1")).digest()
        ok = (m.auth.role == Common_pb2.Role.Value(self.papel)
              and m.auth.challengeOrResponse == certo)
        self.logins.append((Common_pb2.Role.Name(m.auth.role), ok))
        self.cliente = m.auth.userAgent
        r = Message_pb2.BCMessage(); r.sequenceNumber = m.sequenceNumber
        r.authResult.status = (r.authResult.SUCCESS if ok
                               else r.authResult.FAILURE)
        if not ok and self.motivo_recusa:
            r.authResult.description = self.motivo_recusa
        self._enviar(sock, r)
        return ok

    def estado(self):
        from rajant_api import State_pb2
        st = State_pb2.State()
        st.system.uptime = 1000.0
        # A tarefa do rádio e as sessões abertas, como no teste de campo
        # de 10.188.99.9: um TRACE de outra sessão, ainda rodando.
        t = st.task
        t.command.action = t.command.TRACE
        t.command.arguments = "10.188.96.11"
        t.startTime = "2026-09-26 11:59:18"
        t.status.state = t.status.RUNNING
        t.status.id = 3649279092588551
        t.status.adminSessionID = 0x88b00000dba
        for sid, idade in ((0x88b00000dba, 17), (0xcf700000202, 2)):
            a = st.adminSessions.add()
            a.sessionID, a.address, a.port, a.age = (
                sid, "10.188.111.248", 52797, idade)
        st.configuration.saved.general.name = self.nome
        g = st.gps
        g.gpsSwitch.enabled = True
        g.gpsPos.gpsTime = 143025.0 + self._pos
        g.gpsPos.gpsLat = self.lat_nmea
        g.gpsPos.gpsLong = "04325.8538W"
        g.gpsVel.gpsSpeedKph = 0.0 if self.parado else 40.0
        w = st.wireless.add()
        w.name, w.channel, w.noise = "wlan0", 157, -95
        for k in range(self.n_peers):
            p = w.peer.add()
            p.mac = bytes([0x84, 0x8d, 0x84, 0x41, k // 256, k % 256])
            p.ipv4Address = f"10.0.{k // 250}.{k % 250}"
            p.signal, p.rssi, p.cost = -60 - (k % 30), 30 - (k % 20), 5000 + k
            p.encapId = 90000 + k
        return st

    def _trace(self):
        from rajant_api import Common_pb2
        t = Common_pb2.Trace()
        t.host = self.destino_saida
        pa = t.path
        pa.type = pa.WIRELESS_PEER
        pa.name, pa.mac = self.saida, bytes.fromhex("848d8441a60d")
        pa.encapid = self.encap
        pa.cost, pa.hopCost = self.custo, self.salto
        pa.signal, pa.rssi, pa.rate = -89, 20, 65
        pa.channel, pa.freq = 157, 5785
        return t

    def _texto_imtrace(self):
        # A linha exata do campo, com os números deste rádio falso.
        d = self.destino_saida
        if self.sem_custo:
            return (f"Target IP(s):  {d}(396)\n"
                    f"imtrace to 00:00:0C:9F:F1:8C ({d}(396)): "
                    "no route\x00").encode()
        return (f"Target IP(s):  {d}(396)\n"
                "Target MAC(s): 00:00:0C:9F:F1:8C \n"
                f"imtrace to 00:00:0C:9F:F1:8C ({d}(396)):"
                f"peer=84:8D:84:41:A6:0D/wlan0wds33/{self.encap} "
                f"cost={self.custo} hop cost={self.salto} channel=157 "
                "display channel=157 freq=5785 signal=-89 rssi=20 "
                "rate=65\x00").encode()

    def _enviar(self, sock, msg):
        import struct, zlib
        dados = msg.SerializeToString()
        c = zlib.compressobj(wbits=-15)
        dados = c.compress(dados) + c.flush()
        pacote = struct.pack(">ibbbb", len(dados), 2, 0, 0, 0) + dados
        import time as _t
        for i in range(0, len(pacote), self.pedaco):
            sock.sendall(pacote[i:i + self.pedaco])
            if self.atraso:
                _t.sleep(self.atraso)

    def _servir(self, sock, login=False):
        import struct, zlib, gzip
        from rajant_api import Message_pb2
        if login:
            try:
                ok = self._login(sock)
            except Exception:
                return
            if ok is None:
                return                  # calado, com a conexão aberta
            if not ok:
                sock.close(); return
        saida = gzip.compress(self._texto_imtrace() if self.formato == "texto"
                              else self._trace().SerializeToString())
        pedidos_saida = [0]
        tam = max(1, -(-len(saida) // self.fragmentos))
        partes = [saida[i:i + tam] for i in range(0, len(saida), tam)]
        do_trace = (saida, tam, partes)
        while True:
            try:
                cab = rm._bc_ler_exato(sock, 8)
                n, flag = struct.unpack(">ibbbb", cab)[:2]
                corpo = rm._bc_ler_exato(sock, n)
            except Exception:
                return
            if flag == 2:
                corpo = zlib.decompress(corpo, -15)
            m = Message_pb2.BCMessage(); m.ParseFromString(corpo)
            self.pedidos.append(m)
            r = Message_pb2.BCMessage(); r.sequenceNumber = m.sequenceNumber
            if m.HasField("state"):
                st = self.estado(); self._pos += 1
                if m.stateFilterPath:
                    pedidos = set(m.stateFilterPath)
                    for f, _v in list(st.ListFields()):
                        if not self.filtro_ok or f.name not in pedidos:
                            st.ClearField(f.name)
                r.state.CopyFrom(st)
            elif m.HasField("runTask") and m.runTask.action == m.runTask.IPERF3:
                pedidos_saida[0] = 0
                if self.recusa_iperf:
                    r.runTaskResult.status = r.runTaskResult.FAILURE
                    r.runTaskResult.description = self.recusa_iperf
                else:
                    # bytes = o Iperf3Result cru, como o rádio devolve;
                    # texto = a saída do iperf3, em gzip.
                    saida = (self.saida_iperf if isinstance(self.saida_iperf, bytes)
                             else gzip.compress(self.saida_iperf.encode()))
                    tam = max(1, -(-len(saida) // self.fragmentos))
                    partes = [saida[i:i + tam] for i in range(0, len(saida), tam)]
                    r.runTaskResult.status = r.runTaskResult.SUCCESS
                    r.runTaskResult.id = 8
            elif m.HasField("runTask"):
                pedidos_saida[0] = 0          # cada trace monta a saída de novo
                saida, tam, partes = do_trace
                if self.ocupado:
                    if self.ocupado > 0:
                        self.ocupado -= 1
                    r.runTaskResult.status = r.runTaskResult.FAILURE
                    r.runTaskResult.description = (
                        "Cannot run new task TRACE from session[cf700000202,"
                        "::FFFF:10.188.111.248:52916,41,2s]: task TRACE is "
                        "already running")
                    r.runTaskResult.id = 3649279092588551
                elif self.recusa:
                    r.runTaskResult.status = r.runTaskResult.FAILURE
                    r.runTaskResult.description = self.recusa
                else:
                    r.runTaskResult.status = r.runTaskResult.SUCCESS
                    r.runTaskResult.id = 7
            elif m.HasField("taskOutputRequest"):
                o = r.taskOutputResponse
                pedidos_saida[0] += 1
                if pedidos_saida[0] <= self.prontos_apos:
                    # Em campo: FAILED e depois UNAVAILABLE enquanto o rádio
                    # monta a saída.
                    o.status = (o.FAILED if pedidos_saida[0] == 1
                                else o.UNAVAILABLE)
                    self._enviar(sock, r)
                    continue
                i = m.taskOutputRequest.position // tam
                o.data = partes[i]
                if self.id_saida is not None:
                    o.id = self.id_saida
                if self.formato == "texto":
                    o.output.totalSize = len(saida)   # e só isso, como em campo
                elif self.formato == "marcado_texto":
                    # Rádio que declara TEXT numa saída que é protobuf.
                    o.output.content = o.output.TEXT
                else:
                    o.output.compression = o.output.GZIP
                    o.output.content = o.output.PROTO
                if i + 1 < len(partes):
                    o.status = o.FRAGMENT
                    o.position = (i + 1) * tam
                else:
                    o.status = o.SUCCESS
            self._enviar(sock, r)


def _bc_de_teste(radio):
    """Um Breadcrumb DA BIBLIOTECA, ligado ao rádio falso."""
    from rajant_api import Breadcrumb
    bc = Breadcrumb(host="10.0.0.1", port=2300, role="co", password="x")
    bc.connection = radio.conectar()
    bc.authenticated = True
    return bc


@unittest.skipUnless(_tem_bcapi(), "rajant-api/protobuf ausentes")
class TestBCAPIDireto(_ComBCAPIReal, unittest.TestCase):
    """Leitura inteira, filtro de caminho e TRACE, contra o protocolo real."""

    def test_le_a_mensagem_inteira_mesmo_chegando_em_pedacos(self):
        # 400 vizinhos passam de 16 KB: pelo TLS chegam em vários registros,
        # e o recv(65535) único da biblioteca pegaria só o primeiro.
        radio = _RadioBCAPI(peers=400, pedaco=500, atraso=0.003)
        bc = _bc_de_teste(radio)
        st = rm.bc_state(bc)
        self.assertEqual(len(st.wireless[0].peer), 400)
        self.assertGreater(bc._ultimo_tamanho[1], 16384)

    def test_filtro_pede_so_os_ramos_do_survey(self):
        radio = _RadioBCAPI()
        st = rm.estado_da_sessao(_bc_de_teste(radio))
        self.assertEqual(list(radio.pedidos[-1].stateFilterPath),
                         list(rm.CAMINHOS_ESTADO))
        self.assertFalse(st.HasField("configuration"))
        self.assertTrue(st.HasField("gps"))
        self.assertIs(rm._BC_MODO["filtro"], True)

    def test_filtro_nao_entendido_volta_ao_state_inteiro(self):
        # Formato de caminho que o rádio não reconhece: nada volta. A
        # leitura não pode sair vazia — pede o State inteiro, e para de
        # tentar o filtro.
        radio = _RadioBCAPI(filtro_ok=False)
        bc = _bc_de_teste(radio)
        st = rm.estado_da_sessao(bc)
        self.assertTrue(st.HasField("gps"))
        self.assertIs(rm._BC_MODO["filtro"], False)
        rm.estado_da_sessao(bc)
        self.assertFalse(radio.pedidos[-1].stateFilterPath)

    def test_trace_em_fragmentos_comprimidos(self):
        # Como em campo: saída em texto do imtrace, gzip, pronta só depois
        # de FAILED e UNAVAILABLE — e aqui ainda partida em 3 fragmentos.
        radio = _RadioBCAPI(fragmentos=3)
        t = rm.bc_trace(_bc_de_teste(radio), "10.188.96.11")
        self.assertEqual((t["saida"], t["encap"]), ("wlan0wds33", 128433))
        # Custo não sai do trace: o laudo não usa custo.
        self.assertFalse([k for k in t if "custo" in k])
        self.assertEqual((t["sinal"], t["snr"], t["freq"]), (-89, 20, 5785))
        self.assertEqual(t["tipo"], "WIRELESS_PEER")
        pedidos = [m.taskOutputRequest.position for m in radio.pedidos
                   if m.HasField("taskOutputRequest")]
        self.assertEqual(len(pedidos), 3 + 3)   # 3 "ainda não" + 3 pedaços

    def test_trace_em_mensagem_binaria_tambem_serve(self):
        # O Common.proto declara a mensagem Trace; firmware que a devolva
        # em vez do texto tem de dar o mesmo resultado.
        radio = _RadioBCAPI(formato="proto")
        t = rm.bc_trace(_bc_de_teste(radio), "10.188.96.11")
        self.assertEqual(t["encap"], 128433)
        self.assertEqual(t["saida"], "ERM-08 PTP CAM")
        self.assertFalse([k for k in t if "custo" in k])

    def test_saida_real_do_campo(self):
        # Os bytes EXATOS que o rádio 10.188.99.4 devolveu em 26/09/2026.
        import base64
        b = base64.b64decode(
            "H4sIAAAAAAAAA22MywqDMBREu/Yr7lIX1TyMxgtZFIvQRaELfyBoqoJVmwSkf9+H"
            "m0ILw8DMHKbWtjMeTpfQRQhASUyljIsspjTkRRYF9QacD+WHIATfKrGosKIoSwiG"
            "m7e6MeDnP2v48xjhYoxVMkV5xJdXBCXDXCTrqCeytk6QhDKZcg7N7LwqGBPQz8uW"
            "Mi4YNL2eJjOqDNrBLaN+fDVXa+6KpTwHN3STHtU+ZWCdG5TgYLU3SshY7J6IMPIm"
            "+AAAAA==")
        t = rm.trace_de_bytes(b)
        self.assertEqual(t["destino"], "10.188.96.11")
        self.assertEqual((t["saida"], t["encap"], t["mac"]),
                         ("wlan0wds50", 128433, "84:8d:84:f0:82:75"))
        self.assertEqual((t["canal"], t["freq"]), (6, 2437))
        self.assertEqual((t["sinal"], t["snr"], t["taxa"]), (-42, 53, 58.5))

    def test_display_channel_nao_se_confunde_com_channel(self):
        # "display channel=" contém "channel=".
        t = rm.trace_de_texto("imtrace to x (1.1.1.1):peer=a/wlan1/5 "
                              "hop cost=100 cost=900 display channel=11 "
                              "channel=6 freq=2437 signal=-70 rssi=25 rate=6.5")
        self.assertEqual(t["canal"], 6)
        self.assertEqual((t["saida"], t["encap"]), ("wlan1", 5))

    def test_texto_sem_peer_nao_vira_enlace(self):
        # O "sem rota" em texto não foi visto em campo. Sem `peer=` na
        # linha, não há enlace de saída — nunca um vizinho inventado.
        self.assertIsNone(rm.trace_de_texto(
            "Target IP(s):  10.188.96.11\nimtrace to ?: no route\x00"))
        self.assertIsNone(rm.trace_de_texto("qualquer outra coisa"))

    def test_saida_de_outra_tarefa_e_trace_ocupado(self):
        # O rádio roda uma tarefa por vez, de qualquer sessão: a saída que
        # volta pode ser a do TRACE que outro cliente pediu no meio do nosso.
        radio = _RadioBCAPI(id_saida=99)
        with self.assertRaises(rm.TraceOcupado) as ctx:
            rm.bc_trace(_bc_de_teste(radio), "10.188.96.11")
        self.assertIn("tarefa 99", str(ctx.exception))

    def test_saida_para_outro_destino_e_trace_ocupado(self):
        for formato in ("texto", "proto"):
            radio = _RadioBCAPI(destino_saida="10.188.96.1", formato=formato)
            with self.assertRaises(rm.TraceOcupado, msg=formato) as ctx:
                rm.bc_trace(_bc_de_teste(radio), "10.188.96.11")
            self.assertIn("10.188.96.1,", str(ctx.exception))

    def test_trace_binario_sem_rota_nao_vira_enlace(self):
        radio = _RadioBCAPI(formato="proto", custo=2147483647)
        with self.assertRaises(rm.TraceIndisponivel) as ctx:
            rm.bc_trace(_bc_de_teste(radio), "10.188.96.11")
        self.assertNotIsInstance(ctx.exception, rm.TraceOcupado)

    def test_saida_da_nossa_tarefa_e_aceita(self):
        radio = _RadioBCAPI(id_saida=7)        # o id do runTaskResult
        t = rm.bc_trace(_bc_de_teste(radio), "10.188.96.11")
        self.assertEqual(t["destino"], "10.188.96.11")

    def test_sem_rota_nao_vira_enlace_de_saida(self):
        # O InstaMesh marca "sem rota" com o custo no máximo de int32 (ou
        # uint32): o vizinho da linha não é saída nenhuma.
        for v in (2147483647, 4294967295):
            t = rm.trace_de_texto(f"imtrace to x (1.1.1.1):peer=a/wlan0/1 "
                                  f"cost={v} hop cost={v}")
            self.assertIsNone(t)

    def test_trace_recusado_diz_por_que(self):
        radio = _RadioBCAPI(recusa="permission denied for role co")
        with self.assertRaises(rm.TraceIndisponivel) as c:
            rm.bc_trace(_bc_de_teste(radio), "10.188.96.11")
        self.assertIn("permission denied", str(c.exception))

    def test_so_a_tarefa_trace_e_enviada(self):
        # A mesma mensagem pede REBOOT, ZEROIZE, CLEAR, KICK. A ação é
        # constante no código, nunca parâmetro.
        radio = _RadioBCAPI()
        rm.bc_trace(_bc_de_teste(radio), "10.188.96.11")
        acoes = [m.runTask.action for m in radio.pedidos if m.HasField("runTask")]
        from rajant_api import Common_pb2
        self.assertEqual(acoes, [Common_pb2.TaskCommand.TRACE])
        fonte = inspect.getsource(rm.bc_trace).split('"""', 2)[2]
        for perigosa in ("REBOOT", "ZEROIZE", "CLEAR", "KICK", "INSTALL",
                         "SNAPSHOT"):
            self.assertNotIn(perigosa, fonte)

    def test_sessao_nao_conta_resposta_vazia_como_sucesso(self):
        # get_state() da biblioteca devolve False em vez de levantar; contar
        # isso como sucesso zerava as falhas e o rádio mudo nunca saía.
        class Mudo:
            def __init__(s, host=None, port=None, role=None, password=None): pass
            def reachable(s): return True
            def authenticate(s): return True
            def get_state(s, *a, **k): return False
        orig = rm.Breadcrumb
        rm.Breadcrumb = Mudo
        try:
            ses = rm.SessaoRadio("10.0.0.9", porta=2300, role="co", senha="")
            for _ in range(3):
                with self.assertRaises(RuntimeError):
                    ses.estado_bruto()
            self.assertTrue(ses.desistiu)
        finally:
            rm.Breadcrumb = orig


@unittest.skipUnless(_tem_bcapi(), "rajant-api/protobuf ausentes")
class TestColetaComTrace(_ComBCAPIReal, unittest.TestCase):
    """A coleta ao vivo com o enlace de SAÍDA real, como o MeshMapper."""

    def setUp(self):
        super().setUp()
        import coleta_rajant as col
        from rajant_api import Breadcrumb
        self.col = col
        self._orig = rm.Breadcrumb
        radios = self.radios = {}

        # Só a rede é trocada: o login é o da biblioteca, pelo
        # rm.autenticar, contra o desafio do rádio falso.
        class BCFalso(Breadcrumb):
            def reachable(s): return True
            def setup_connection_socket(s):
                s.connection = radios[s.host].conectar(login=True)
        rm.Breadcrumb = BCFalso

    def tearDown(self):
        rm.Breadcrumb = self._orig
        super().tearDown()

    def _rodar(self, radio, segundos=2.0, **kw):
        return self._rodar_varios({"10.0.0.6": ("CA-1006", radio)},
                                  segundos, **kw)

    def _rodar_varios(self, frota, segundos=2.0, **kw):
        """frota: {ip: (nome, _RadioBCAPI)} — lidos ao mesmo tempo, como
        os 48 trabalhadores fazem na mina."""
        import time as _t, threading as _th
        for ip, (_n, r) in frota.items():
            self.radios[ip] = r
        avisos = []
        c = self.col.Coleta({ip: n for ip, (n, _r) in frota.items()},
                            passo_m=1.0, aviso=avisos.append, **kw)
        th = _th.Thread(target=c.rodar, args=(0,), daemon=True)
        th.start(); _t.sleep(segundos); c.parar(); th.join(15)
        return c, avisos

    def test_amostra_leva_o_enlace_de_saida(self):
        # O trace diz a saída por MAC/interface/encap; o nome vem do serial
        # que a descoberta leu (encap = sufixo do serial).
        malha = {"10.188.97.80": {"nome": "ERM-08 PTP CAM", "serial": 128433}}
        c, _ = self._rodar(_RadioBCAPI(), malha=malha)
        self.assertTrue(c.amostras)
        a = c.amostras[0]
        self.assertEqual(a["servidor"], "ERM-08 PTP CAM")
        # O custo que o trace traz não entra na amostra.
        self.assertFalse([k for k in a if "custo" in k or k.startswith("enl_")])
        self.assertEqual((a["sinal"], a["snr"]), (-89, 20))
        self.assertEqual(a["banda"], "5.8 GHz")
        # A leitura enxuta não traz `configuration`: o nome é o da
        # descoberta, não o IP que o parser devolveria.
        self.assertEqual(a["radio"], "CA-1006")
        self.assertGreater(c.trace_ok, 0)

    def test_saida_sem_nome_conhecido_fica_com_a_interface(self):
        # Como o MeshMapper grava (path.name = "wlan0wds33").
        c, _ = self._rodar(_RadioBCAPI())
        self.assertEqual(c.amostras[0]["servidor"], "wlan0wds33")

    def test_sem_rota_nao_inventa_enlace_de_saida(self):
        # Custo no máximo de int32 é o "sem rota" do InstaMesh: a amostra
        # fica com o vizinho de sinal mais forte, como sem trace.
        c, _ = self._rodar(_RadioBCAPI(custo=2147483647))
        self.assertTrue(c.amostras)
        self.assertEqual(c.trace_ok, 0)
        self.assertGreater(c.trace_falhas, 0)
        self.assertNotIn(c.amostras[0]["servidor"], ("ERM-08 PTP CAM", "wlan0wds33"))
        self.assertTrue([m for m in c.trace_motivos if "sem enlace de saída" in m])

    def test_recusa_tira_so_aquele_radio_do_trace(self):
        c, avisos = self._rodar(_RadioBCAPI(recusa="permission denied"))
        self.assertTrue(c.amostras, "a recusa do trace parou a coleta")
        self.assertNotIn(c.amostras[-1]["servidor"], ("ERM-08 PTP CAM", "wlan0wds33"))
        self.assertIn("permission denied", c.trace_sem["10.0.0.6"])
        self.assertIsNone(c.trace_parado)       # um rádio só não desliga tudo
        # Uma vez durante a coleta (o resumo do fim repete, de propósito).
        self.assertEqual(len([l for l in avisos
                              if l.startswith("trace em")
                              and "permission denied" in l]), 1)
        self.assertEqual(len([l for l in avisos if "sem trace nesta" in l]), 1)
        self.assertTrue([l for l in avisos if l.strip() == "1x  permission denied"])
        # Recusou uma vez: não se pede mais trace àquele rádio.
        pedidos = [m for m in self.radios["10.0.0.6"].pedidos
                   if m.HasField("runTask")]
        self.assertEqual(len(pedidos), 1)

    def test_um_radio_sem_caminho_nao_desliga_o_trace_dos_outros(self):
        # O "trace desligado" da primeira coleta com trace: a primeira falha
        # de qualquer rádio, antes de algum sucesso, desligava de todos.
        # O rádio bom demora mais a responder: a falha chega ANTES de
        # qualquer sucesso, como no campo.
        c, avisos = self._rodar_varios({
            "10.0.0.6": ("CA-1006", _RadioBCAPI(prontos_apos=12)),
            "10.0.0.7": ("CA-1007", _RadioBCAPI(sem_custo=True))},
            segundos=6.0)
        self.assertIsNone(c.trace_parado)
        bons = [a for a in c.amostras if a["radio"] == "CA-1006"]
        self.assertTrue(bons and all(a["servidor"] == "wlan0wds33" for a in bons))
        self.assertIn("10.0.0.7", c.trace_sem)
        self.assertIn("no route", c.trace_sem["10.0.0.7"])
        # O que o rádio disse aparece na tela, para aprender o formato.
        self.assertTrue([l for l in avisos if "no route" in l])

    def test_coleta_toda_so_desliga_quando_nenhum_consegue(self):
        frota = {f"10.0.0.{10 + k}": (f"CA-{k}", _RadioBCAPI(recusa="negado"))
                 for k in range(5)}
        c, avisos = self._rodar_varios(frota, segundos=3.0)
        self.assertIsNotNone(c.trace_parado)
        self.assertEqual(len([l for l in avisos if "trace desligado" in l]), 1)
        self.assertTrue(c.amostras)

    def test_desligado_na_tela_nao_pede_trace(self):
        radio = _RadioBCAPI()
        c, _ = self._rodar(radio, trace_destino=None)
        self.assertTrue(c.amostras)
        self.assertFalse([m for m in radio.pedidos if m.HasField("runTask")])

    def test_radio_parado_fica_com_uma_leitura_e_sem_trace_repetido(self):
        radio = _RadioBCAPI(parado=True)
        # Parado é relido a cada `parado_s`; 1 s para caber no teste.
        c, _ = self._rodar(radio, segundos=4.0, parado_s=1.0)
        self.assertEqual(len(c.amostras), 1)
        self.assertGreater(c.n_parados, 0)
        self.assertEqual(c.status()["parados"], c.n_parados)
        traces = [m for m in radio.pedidos if m.HasField("runTask")]
        self.assertEqual(len(traces), 1)     # o parado não ocupa a tarefa

    def test_trace_ocupado_nao_tira_o_radio_e_volta_na_leitura_seguinte(self):
        # Campo, 26/09/2026: "task TRACE is already running" em EH-6001,
        # CA-1013, CA-1020 e EH-6102, e a v17 tirava cada um do trace na
        # primeira vez.
        c, avisos = self._rodar(_RadioBCAPI(ocupado=3), segundos=6.0)
        self.assertNotIn("10.0.0.6", c.trace_sem)
        self.assertIsNone(c.trace_parado)
        self.assertEqual(c.trace_ocupado, 3)
        self.assertGreater(c.trace_ok, 0)
        self.assertEqual(c.amostras[-1]["servidor"], "wlan0wds33")
        self.assertEqual(len([l for l in avisos if "trace ocupado" in l]), 1)
        # Motivos agrupados sem a sessão, que muda a cada vez.
        self.assertEqual(
            c.trace_motivos,
            {"Cannot run new task TRACE: task TRACE is already running": 3})

    def test_trace_sempre_ocupado_avisa_uma_vez_e_segue_tentando(self):
        with mock.patch.object(self.col.Coleta, "OCUPADO_SEGUIDAS", 3):
            c, avisos = self._rodar(_RadioBCAPI(ocupado=-1), segundos=5.0)
        self.assertNotIn("10.0.0.6", c.trace_sem)
        self.assertGreater(c.trace_ocupado, 3)          # seguiu tentando
        self.assertEqual(len([l for l in avisos if "o tempo todo" in l]), 1)
        self.assertTrue(c.amostras)

    def test_login_aceita_co_minusculo(self):
        # A rajant-api só conhece "CO": com "co" o authenticate() dela dava
        # KeyError, engolido, e a tela dizia "autenticacao falhou" nos 156.
        radio = _RadioBCAPI(senha="segredo")
        c, _ = self._rodar(radio, role="co", senha="segredo")
        self.assertTrue(c.amostras)
        self.assertEqual(radio.logins[0], ("CO", True))
        self.assertEqual(radio.cliente, "site_survey")   # visível no rádio

    def test_senha_errada_diz_o_que_o_radio_respondeu(self):
        self.radios["10.0.0.6"] = _RadioBCAPI(senha="certa")
        ses = rm.SessaoRadio("10.0.0.6", 2300, "CO", "errada ")
        with self.assertRaises(PermissionError) as cm:
            ses.estado_bruto()
        msg = str(cm.exception)
        self.assertIn("authentication failed", msg)
        self.assertIn("confira usuário e senha", msg)
        self.assertIn("espaço no começo ou no fim", msg)

    def test_login_sem_resposta_diz_em_que_etapa_parou(self):
        # O arquivo de campo de 10.188.99.5 dizia só "sem resposta do rádio
        # no login": não dava para separar rede de login.
        self.radios["10.0.0.6"] = _RadioBCAPI(mudo_no_login="desafio")
        bc = rm.Breadcrumb(host="10.0.0.6", port=2300, role="CO", password="")
        etapas = []
        with self.assertRaises(TimeoutError) as cm:
            rm.autenticar(bc, etapas=etapas, prazo_s=0.3, reserva=False)
        self.assertIn("conectou, mas o rádio não mandou o desafio", str(cm.exception))
        self.assertEqual([n for n, _ in etapas], ["conexão TLS", "parou: desafio"])

    def test_se_o_login_daqui_falha_o_da_biblioteca_entra(self):
        radio = _RadioBCAPI(mudo_no_login="agente")
        self.radios["10.0.0.6"] = radio
        bc = rm.Breadcrumb(host="10.0.0.6", port=2300, role="co", password="")
        etapas = []
        self.assertTrue(rm.autenticar(bc, etapas=etapas, prazo_s=0.3))
        self.assertIn("authenticate() da biblioteca: entrou", [n for n, _ in etapas])
        self.assertEqual(radio.logins, [("CO", True)])
        # A sessão que entrou pela reserva lê normalmente.
        self.assertEqual(rm.bc_state(bc, ["gps"]).configuration.saved.general.name, "")
        self.assertTrue(rm.bc_state(bc, None).configuration.saved.general.name)

    def test_conexao_da_biblioteca_usa_o_prazo_daqui(self):
        # A biblioteca conecta com 2 s fixos, aperto de mão TLS incluído.
        import rajant_api
        visto = {}
        class Conn:
            def __init__(s, soc): visto["prazo"] = soc.gettimeout(); s.soc = soc
            def connect(s, end): visto["end"] = end
            def settimeout(s, t): visto["depois"] = t
        with mock.patch.object(rajant_api, "wrap_socket", Conn):
            bc = rajant_api.Breadcrumb(host="10.9.9.9", port=2300, role="CO",
                                       password="")
            rm._conectar(bc, 5.0)
            bc.connection.soc.close()
        self.assertEqual(visto, {"prazo": 5.0, "end": ("10.9.9.9", 2300),
                                 "depois": 5.0})

    def test_usuario_que_nao_existe_e_dito_antes_de_ir_a_rede(self):
        self.assertEqual(rm.conferir_papel(" co "), "CO")
        with self.assertRaises(ValueError) as cm:
            rm.conferir_papel("operador")
        self.assertIn("VIEW", str(cm.exception))
        self.assertIn("CO", str(cm.exception))

    def test_sessao_derrubada_fecha_o_socket(self):
        # A Breadcrumb não tem close(): soltar a referência deixava a sessão
        # aberta no rádio, com o TRACE dela ocupando a tarefa.
        radio = _RadioBCAPI()
        self.radios["10.0.0.6"] = radio
        ses = rm.SessaoRadio("10.0.0.6", 2300, "CO", "")
        ses.estado_bruto()
        lado_do_radio = radio.conexoes[-1]
        # Referência viva ao socket, como a de uma leitura que ainda o usa:
        # sem ela, o coletor de lixo fechava o socket e o teste não via a
        # diferença.
        nosso_lado = ses.bc.connection
        ses.fechar()
        lado_do_radio.settimeout(2)
        self.assertEqual(lado_do_radio.recv(1), b"")   # o outro lado fechou
        self.assertIsNotNone(nosso_lado)

    def test_descreve_a_tarefa_e_a_sessao_dona(self):
        txt = rm.descrever_tarefa(_RadioBCAPI().estado())
        self.assertIn("TRACE 10.188.96.11", txt)
        self.assertIn("RUNNING", txt)
        self.assertIn("88b00000dba: 10.188.111.248:52797  17 s", txt)
        self.assertEqual(txt.count("dona da tarefa"), 1)

    def test_diagnostico_espera_o_trace_ocupado(self):
        import tempfile
        self.radios["10.0.0.6"] = _RadioBCAPI(ocupado=2)
        alvo = self.col.testar_trace("10.0.0.6", "10.188.96.11",
                                     pasta=tempfile.mkdtemp(),
                                     aviso=lambda t: None)
        txt = alvo.read_text(encoding="utf-8")
        self.assertIn("TRACE ocupado", txt)
        self.assertIn("dona da tarefa", txt)
        self.assertIn("RESULTADO DO TRACE\nOK", txt)
        self.assertIn("depois de 2 tentativa(s)", txt)

    def test_diagnostico_de_campo_grava_o_que_o_radio_respondeu(self):
        import tempfile
        self.radios["10.0.0.6"] = _RadioBCAPI()
        pasta = tempfile.mkdtemp()
        alvo = self.col.testar_trace("10.0.0.6", "10.188.96.11",
                                     pasta=pasta, aviso=lambda t: None)
        txt = alvo.read_text(encoding="utf-8")
        self.assertIn("── ping\nresponde", txt)
        self.assertIn("autenticação\nok", txt)
        for etapa in ("conexão TLS", "desafio recebido", "resultado recebido"):
            self.assertIn(etapa, txt)
        self.assertIn("filtro 'gps'", txt)
        self.assertIn("RESULTADO DO TRACE\nOK", txt)
        self.assertIn("saida: wlan0wds33", txt)
        # A parte interpretada não mostra custo; só a linha crua do rádio.
        interpretado = txt.split("RESULTADO DO TRACE", 1)[1]
        self.assertNotIn("custo", interpretado)
        self.assertIn("saída (base64)", txt)


class TestDescobrirMalha(unittest.TestCase):
    """Descoberta sem o peso do coletor: sem métrica, sem cache, sem
    filtro de tag. O app de coleta precisa ver TUDO que responde para o
    usuário decidir."""

    FROTA = {"10.0.0.1": ("ERB-07", 0.0, 0.0),
             "10.0.0.2": ("CA-1006", 40.0, 0.0),
             "10.0.0.3": ("PCP-002", None, 0.0)}   # sem GPS

    def setUp(self):
        import time as _t
        self._orig = rm.Breadcrumb
        rm.Breadcrumb = _rajant_falsa(self.FROTA, [_t.time()])

    def tearDown(self):
        rm.Breadcrumb = self._orig

    # `incluir_conhecidos=False` nestes: aqui se testa a MECÂNICA de
    # seguir peers. A lista embutida da mina real entraria junto e
    # afogaria a malha de três rádios do teste.
    def test_segue_os_peers_a_partir_do_seed(self):
        r = rm.descobrir_malha(["10.0.0.1"], incluir_conhecidos=False)
        self.assertEqual(set(r), set(self.FROTA))

    def test_marca_quem_nao_tem_gps(self):
        # Quem não sabe onde está não vai para o mapa. Dizer isso na
        # lista evita o usuário marcar e descobrir no fim que não saiu
        # ponto nenhum.
        r = rm.descobrir_malha(["10.0.0.1"], incluir_conhecidos=False)
        self.assertFalse(r["10.0.0.3"]["tem_gps"])
        self.assertTrue(r["10.0.0.2"]["tem_gps"])

    def test_radio_que_nao_responde_entra_com_o_motivo(self):
        r = rm.descobrir_malha(["10.9.9.9"], incluir_conhecidos=False)
        self.assertIn("10.9.9.9", r)
        self.assertTrue(r["10.9.9.9"]["erro"])

    def test_sem_seguir_peers_fica_so_no_seed(self):
        r = rm.descobrir_malha(["10.0.0.1"], seguir_peers=False,
                               incluir_conhecidos=False)
        self.assertEqual(set(r), {"10.0.0.1"})

    def test_limite_impede_varredura_sem_fim(self):
        r = rm.descobrir_malha(["10.0.0.1"], limite=2,
                               incluir_conhecidos=False)
        self.assertLessEqual(len(r), 2)


class TestMalhaConhecida(unittest.TestCase):
    """Partir de um seed só não basta.

    `ipv4Address` é OPCIONAL no State.Peer. Um rádio cujos vizinhos só
    trazem MAC não leva a busca a lugar nenhum — em campo, partindo do
    10.188.96.140, a descoberta achou UM equipamento numa malha de 150.
    Por isso cada rádio conhecido é um ponto de partida próprio.
    """

    # Vizinho SEM ipv4Address: reproduz o caso real.
    ST = ('configuration {\n  saved {\n    general {\n      name: "%s"\n'
          '    }\n  }\n}\nwireless {\n  name: "wlan0"\n  channel: 157\n'
          '  peer {\n    mac: "aa:bb"\n    signal: -70\n    rssi: 25\n  }\n}\n')

    def setUp(self):
        self._orig = rm.Breadcrumb
        vivos = dict(list(rm.REDE_CONHECIDA.items())[:5])
        st = self.ST

        class F:
            def __init__(s, host, port=None, role=None, password=None):
                s.h = host
            def reachable(s):    return s.h in vivos
            def authenticate(s): return True
            def get_state(s, *a, **k): return st % (vivos[s.h] or s.h)
        rm.Breadcrumb = F
        self.vivos = vivos

    def tearDown(self):
        rm.Breadcrumb = self._orig

    def test_a_lista_embutida_tem_a_frota(self):
        self.assertGreater(len(rm.REDE_CONHECIDA), 100)
        nomes = [v for v in rm.REDE_CONHECIDA.values() if v]
        self.assertTrue(any(n.startswith("ERB") for n in nomes))
        self.assertTrue(any(n.startswith("CA-") for n in nomes))

    def test_seed_sozinho_com_vizinho_sem_ip_nao_expande(self):
        # A regressão de campo, reproduzida: sem a lista, acha um só.
        um = next(iter(self.vivos))
        r = rm.descobrir_malha([um], incluir_conhecidos=False)
        self.assertEqual(len(r), 1)

    def test_com_a_lista_embutida_acha_todos_os_que_respondem(self):
        r = rm.descobrir_malha([], incluir_conhecidos=True)
        resp = {v["nome"] for v in r.values() if not v["erro"]}
        self.assertEqual(len(resp), len(self.vivos))

    def test_quem_nao_responde_aparece_com_nome_e_motivo(self):
        # Uma tela com dezenas de linhas de IP cru não diz quais
        # equipamentos estão fora.
        r = rm.descobrir_malha([], incluir_conhecidos=True)
        fora = [v for v in r.values() if v["erro"]]
        self.assertTrue(fora)
        com_nome = [v for v in fora if v["nome"] != v["ip"]]
        self.assertTrue(com_nome, "radio fora do ar perdeu o nome conhecido")
        self.assertTrue(all(v["erro"] for v in fora))

    def test_conta_vizinhos_com_e_sem_ip_separado(self):
        # "achei só o seed" e "achei vizinhos mas nenhum tinha IP" sao
        # problemas diferentes; sem separar, viram o mesmo sintoma.
        um = next(iter(self.vivos))
        r = rm.descobrir_malha([um], incluir_conhecidos=False)
        v = r[um]
        self.assertEqual(v["vizinhos"], 1)
        self.assertEqual(v["vizinhos_com_ip"], 0)
        self.assertGreater(v["bytes_state"], 0)

    def test_sem_partida_nenhuma_falha_com_motivo(self):
        with self.assertRaises(RuntimeError):
            rm.descobrir_malha([], incluir_conhecidos=False)


class TestGetStateDevolveObjeto(unittest.TestCase):
    """`bc.get_state()` devolve o OBJETO State, não texto.

    Quem converte é o `parse_state`, com `str()`. Medir o tamanho do
    retorno antes disso estourou em campo com

        TypeError: object of type 'State' has no len()

    e a exceção matou as 156 threads de uma vez: a tela ficou vazia e o
    traceback saiu no console, que quem usa a janela não vê.
    """

    class FakeState:
        """Objeto sem __len__, como o State do protobuf."""
        def __init__(self, texto): self._t = texto
        def __str__(self):  return self._t

    def setUp(self):
        self._orig = rm.Breadcrumb
        vivos = dict(list(rm.REDE_CONHECIDA.items())[:3])
        FS = self.FakeState
        st = ('configuration {\n  saved {\n    general {\n      name: "%s"\n'
              '    }\n  }\n}\nwireless {\n  name: "wlan0"\n  channel: 157\n'
              '  peer {\n    ipv4Address: "10.0.0.9"\n    signal: -70\n'
              '    rssi: 25\n  }\n}\n')

        class F:
            def __init__(s, host, port=None, role=None, password=None):
                s.h = host
            def reachable(s):    return s.h in vivos
            def authenticate(s): return True
            def get_state(s, *a, **k):
                return FS(st % (vivos[s.h] or s.h))
        rm.Breadcrumb = F
        self.vivos = vivos

    def tearDown(self):
        rm.Breadcrumb = self._orig

    def test_descoberta_lida_com_o_objeto_state(self):
        r = rm.descobrir_malha(list(self.vivos), incluir_conhecidos=False)
        resp = [v for v in r.values() if not v.get("erro")]
        self.assertEqual(len(resp), len(self.vivos),
                         f"nenhum respondeu: {[v.get('erro') for v in r.values()]}")
        self.assertTrue(all(v["bytes_state"] > 0 for v in resp))

    def test_falha_interna_vira_linha_na_tela_e_nao_thread_morta(self):
        # A propriedade que faltava: erro de programação dentro do worker
        # tem de aparecer como motivo naquele rádio, não sumir.
        class Explode:
            def __init__(s, host, port=None, role=None, password=None): pass
            def reachable(s):    return True
            def authenticate(s): return True
            def get_state(s, *a, **k):
                class SemNada:
                    def __str__(s2): raise RuntimeError("boom interno")
                return SemNada()
        rm.Breadcrumb = Explode
        r = rm.descobrir_malha(["10.0.0.1"], incluir_conhecidos=False)
        self.assertIn("10.0.0.1", r)
        self.assertTrue(r["10.0.0.1"]["erro"],
                        "erro interno sumiu em vez de virar motivo")


class TestListaDeIpsDeArquivo(unittest.TestCase):
    """Outra mina, outra lista: a de arquivo continua aceita."""

    def _tmp(self, nome, texto):
        import tempfile
        d = Path(tempfile.mkdtemp()); p = d / nome
        p.write_text(texto, encoding="utf-8")
        return p

    def test_le_o_cache_do_coletor(self):
        p = self._tmp("c.json", json.dumps({
            "10.0.0.1": {"nome": "ERB-07", "falhas": 2},
            "10.0.0.2": {"nome": "CA-1006", "falhas": 0}}))
        self.assertEqual(rm.ler_lista_de_ips(p),
                         {"10.0.0.1": "ERB-07", "10.0.0.2": "CA-1006"})

    def test_le_texto_com_um_ip_por_linha(self):
        p = self._tmp("c.txt", "# comentario\n10.0.0.1, ERB-07\n10.0.0.2\n\n")
        self.assertEqual(rm.ler_lista_de_ips(p),
                         {"10.0.0.1": "ERB-07", "10.0.0.2": "10.0.0.2"})

    def test_arquivo_sem_ip_falha_com_motivo(self):
        p = self._tmp("c.txt", "nada aqui\noutra linha\n")
        with self.assertRaises(RuntimeError):
            rm.ler_lista_de_ips(p)

    def test_arquivo_inexistente_falha_com_motivo(self):
        with self.assertRaises(RuntimeError):
            rm.ler_lista_de_ips("/nao/existe/lista.json")


class TestAgendaPorDeslocamento(unittest.TestCase):
    """Ler todo mundo a cada N segundos gasta o orçamento em quem está
    parado: a captura real da ERM-12 tem 1.095 leituras e ZERO metro
    coberto. Aqui a pergunta é quem já andou o suficiente."""

    def setUp(self):
        import coleta_rajant as col
        self.col = col
        self.ag = col.Agenda(passo_m=15.0, parado_s=30.0)

    def test_radio_nunca_lido_tem_prioridade_maxima(self):
        self.assertEqual(self.ag.prioridade("novo", 0.0), float("inf"))

    def test_quem_anda_rapido_vence_antes(self):
        self.ag.registrar("rapido", 0.0, -18.9, -43.4, 40.0)
        self.ag.registrar("lento", 0.0, -18.9, -43.4, 5.0)
        # 1,35 s a 40 km/h = 15 m; a 5 km/h seriam quase 11 s.
        self.assertGreater(self.ag.prioridade("rapido", 1.4), 1.0)
        self.assertLess(self.ag.prioridade("lento", 1.4), 1.0)

    def test_parado_ainda_e_lido_de_vez_em_quando(self):
        # Prioridade zero nunca seria eleita, e o censo de vizinhos dele
        # morreria junto.
        self.ag.registrar("parado", 0.0, -18.9, -43.4, 0.0)
        self.assertLess(self.ag.prioridade("parado", 10.0), 1.0)
        self.assertGreaterEqual(self.ag.prioridade("parado", 31.0), 1.0)

    def test_so_elege_quem_ja_venceu_o_alvo(self):
        self.ag.registrar("a", 0.0, -18.9, -43.4, 40.0)
        self.assertEqual(self.ag.eleger(["a"], 0.1, 5), [])
        self.assertEqual(self.ag.eleger(["a"], 2.0, 5), ["a"])

    def test_orcamento_por_ciclo_e_respeitado(self):
        for i in range(20):
            self.ag.registrar(f"r{i}", 0.0, -18.9, -43.4, 40.0)
        self.assertEqual(len(self.ag.eleger([f"r{i}" for i in range(20)],
                                            5.0, 6)), 6)


class TestColetaAoVivo(unittest.TestCase):
    """A coleta ponta a ponta, contra uma malha falsa que se move."""

    FROTA = {"10.0.0.10": ("CA-1006", 40.0, 0.0),
             "10.0.0.90": ("ERB-07", 0.0, 0.0)}

    def setUp(self):
        import time as _t, coleta_rajant as col
        self.col = col
        self.t0 = [_t.time()]
        self._orig = rm.Breadcrumb

    def tearDown(self):
        rm.Breadcrumb = self._orig

    def _rodar(self, segundos=3.0, passo_m=15.0, gps_hz=10.0):
        import time as _t, threading as _th
        rm.Breadcrumb = _rajant_falsa(self.FROTA, self.t0, latencia=0.01,
                                      gps_hz=gps_hz)
        c = self.col.Coleta({ip: v[0] for ip, v in self.FROTA.items()},
                            passo_m=passo_m, aviso=lambda t: None)
        th = _th.Thread(target=c.rodar, args=(0,), daemon=True)
        th.start(); _t.sleep(segundos); c.parar(); th.join(10)
        return c

    def test_coleta_amostras_com_posicao_e_vizinhos(self):
        c = self._rodar()
        self.assertGreater(len(c.amostras), 0)
        self.assertGreater(len(c.peers), 0)
        self.assertTrue(all(a["lat"] is not None for a in c.amostras))

    def test_posicao_repetida_nao_vira_amostra(self):
        # O caso que enche o arquivo de ponto empilhado: o módulo não
        # atualizou, a leitura traz a posição velha. A releitura mínima
        # de 1 s já evita a maior parte com GPS a 1 Hz; com um módulo mais
        # lento (0,5 Hz) e alvo de 1 m, a coleta ainda pede antes de o GPS
        # entregar — e o descarte tem de segurar.
        c = self._rodar(segundos=3.5, passo_m=1.0, gps_hz=0.5)
        self.assertGreater(c.n_repetidos, 0,
                           "nenhuma posicao repetida foi descartada")
        self.assertLess(len(c.amostras), c.n_lidos)
        # Cada amostra gravada tem um gpsTime diferente da anterior.
        vistos = {}
        for a in c.amostras:
            vistos.setdefault(a["radio"], []).append((a["lat"], a["lon"]))
        for r, pts in vistos.items():
            self.assertEqual(len(pts), len(set(pts)),
                             f"{r} gravou a mesma posicao duas vezes")

    def test_gps_rapido_nao_descarta_nada(self):
        c = self._rodar(segundos=3.0, passo_m=1.0, gps_hz=20.0)
        self.assertEqual(c.n_repetidos, 0)

    def test_passo_real_acompanha_o_alvo(self):
        c = self._rodar(segundos=6.0, passo_m=15.0)
        passo = c._passo_real()
        self.assertIsNotNone(passo)
        # Folga generosa: o que se afirma é que o alvo governa o
        # espaçamento, não que ele seja exato.
        self.assertLess(passo, 15.0 * 3)

    def test_radio_parado_nao_domina_as_amostras(self):
        # A ERB fixa não pode gerar tanta amostra quanto o caminhão: era
        # exatamente isso que enchia o arquivo sem cobrir metro nenhum.
        c = self._rodar(segundos=6.0, passo_m=15.0)
        por = {}
        for a in c.amostras:
            por[a["radio"]] = por.get(a["radio"], 0) + 1
        self.assertGreater(por.get("CA-1006", 0), por.get("ERB-07", 0))

    def test_radio_lento_nao_segura_o_rapido(self):
        # O buraco de 60-80 m entre bolhas no mapa do cliente: a coleta
        # andava em LOTES e esperava o mais lento do lote. Um rádio de 3 s
        # travava todos os outros por 3 s — 33 m de caminhão a 40 km/h
        # sem leitura. Com trabalhadores independentes, o rápido segue
        # sendo lido no ritmo dele.
        import time as _t, threading as _th
        frota = {"10.0.0.10": ("CA-1006", 40.0, 0.0),
                 "10.0.0.11": ("CA-1048", 40.0, 90.0),
                 "10.0.0.66": ("CA-LENTO", 40.0, 180.0)}
        rm.Breadcrumb = _rajant_falsa(frota, self.t0, gps_hz=10.0,
                                      latencia={"10.0.0.66": 3.0})
        c = self.col.Coleta({ip: v[0] for ip, v in frota.items()},
                            passo_m=5.0, aviso=lambda t: None)
        th = _th.Thread(target=c.rodar, args=(0,), daemon=True)
        th.start(); _t.sleep(4.0); c.parar(); th.join(15)
        por = {}
        for a in c.amostras:
            por[a["radio"]] = por.get(a["radio"], 0) + 1
        # Em 4 s: o lento cabe ~1 vez; os rápidos, com releitura mínima de
        # 1 s, ~4 vezes. Em lote, os três andariam juntos no ritmo do lento.
        self.assertLessEqual(por.get("CA-LENTO", 0), 2)
        self.assertGreaterEqual(por.get("CA-1006", 0), 3, por)
        self.assertGreaterEqual(por.get("CA-1048", 0), 3, por)

    def test_sem_gpsvel_a_velocidade_sai_do_deslocamento(self):
        # `gpsVel` é opcional no Gps.proto. Sem ele, o caminhão caía no
        # ritmo do rádio parado — uma leitura a cada 30 s, 300 m entre
        # amostras a 40 km/h.
        ag = self.col.Agenda(passo_m=10.0, parado_s=30.0)
        ag.registrar("ca", 0.0, -18.9000, -43.4, None)
        ag.registrar("ca", 1.0, -18.9001, -43.4, None)     # ~11 m em 1 s
        self.assertAlmostEqual(ag.ultimo["ca"]["vel"], 40.0, delta=1.5)
        self.assertGreaterEqual(ag.prioridade("ca", 2.0), 1.0)

    def test_posicao_repetida_nao_zera_a_velocidade_estimada(self):
        # Registrar a posição velha com o relógio novo faria a velocidade
        # estimada dar zero, e o caminhão iria para o ritmo de parado.
        ag = self.col.Agenda(passo_m=10.0, parado_s=30.0)
        ag.registrar("ca", 0.0, -18.9000, -43.4, None)
        ag.registrar("ca", 1.0, -18.9001, -43.4, None)
        ag.adiar("ca", 2.0)                    # leu, GPS sem posição nova
        self.assertAlmostEqual(ag.ultimo["ca"]["vel"], 40.0, delta=1.5)
        self.assertEqual(ag.prioridade("ca", 2.5), 0.0)    # releitura mínima
        self.assertGreaterEqual(ag.prioridade("ca", 3.1), 1.0)

    def test_numero_do_ponto_bate_com_a_posicao_da_amostra(self):
        # `cobertura_disponivel` casa vizinho e amostra pela POSIÇÃO na
        # lista. Com leituras terminando em paralelo, um contador à parte
        # descasaria os dois e o RSSI de um ponto iria para outro.
        c = self._rodar(segundos=3.0, passo_m=5.0)
        for p in c.peers:
            a = c.amostras[p["ponto"] - 1]
            self.assertEqual((a["lat"], a["lon"], a["radio"]),
                             (p["lat"], p["lon"], p["movel"]))

    def test_parar_no_meio_preserva_o_que_ja_foi_coletado(self):
        c = self._rodar(segundos=2.0)
        n = len(c.amostras)
        self.assertGreater(n, 0)
        self.assertIsNotNone(c.fim)

    def test_sem_alvo_nenhum_falha_com_motivo(self):
        with self.assertRaises(RuntimeError):
            self.col.Coleta({}, aviso=lambda t: None).rodar(0)

    def test_conecta_com_porta_usuario_e_senha_nos_lugares_certos(self):
        """A troca de argumentos que zerou uma coleta inteira.

        `SessaoRadio(ip, porta, role, senha, ...)` recebia
        `(ip, role, senha, porta)`: a porta virava "VIEW", o usuário
        virava a senha e a senha virava 2300. Toda conexão falhava — 139
        falhas e zero amostra — e nada acusava, porque o Breadcrumb falso
        aceitava qualquer coisa sem olhar.

        Agora ele CONFERE. É o que transforma um fake em teste.
        """
        import time as _t, threading as _th
        recebidos = []

        class FakeBC:
            def __init__(s, host, port=None, role=None, password=None):
                recebidos.append({"host": host, "port": port,
                                  "role": role, "password": password})
                s.h = host
            def reachable(s):    return True
            def authenticate(s): return True
            def get_state(s, *a, **k):
                return ('configuration {\n  saved {\n    general {\n'
                        '      name: "CA-1"\n    }\n  }\n}\n'
                        'wireless {\n  name: "wlan0"\n  channel: 157\n}\n')
        rm.Breadcrumb = FakeBC
        c = self.col.Coleta({"10.0.0.1": "CA-1"}, role="co", senha="segredo",
                            porta=2300, aviso=lambda t: None)
        th = _th.Thread(target=c.rodar, args=(0,), daemon=True)
        th.start(); _t.sleep(1.0); c.parar(); th.join(10)

        self.assertTrue(recebidos, "nem tentou conectar")
        r = recebidos[0]
        self.assertEqual(r["host"], "10.0.0.1")
        self.assertEqual(r["port"], 2300, f"porta errada: {r}")
        self.assertEqual(r["role"], "co", f"usuario errado: {r}")
        self.assertEqual(r["password"], "segredo", f"senha errada: {r}")

    def test_radio_descartado_volta_a_ser_tentado(self):
        """`SessaoRadio` desiste após 3 falhas e nunca mais tenta.

        Para o survey curto de onde ela veio isso está certo; numa coleta
        de turno, não: um caminhão que passa vinte segundos atrás de uma
        bancada sairia do levantamento para o resto do dia.
        """
        import time as _t, threading as _th
        estado = {"vivo": False, "tentativas": 0}
        ST = ('configuration {\n  saved {\n    general {\n      name: "CA-1"\n'
              '    }\n  }\n}\ngps {\n  gpsSwitch {\n    enabled: true\n  }\n'
              '  gpsPos {\n    gpsTime: 143025.0\n    gpsLat: "1853.6443S"\n'
              '    gpsLong: "04325.8538W"\n  }\n}\n'
              'wireless {\n  name: "wlan0"\n  channel: 157\n}\n')

        class Intermitente:
            def __init__(s, host, port=None, role=None, password=None):
                estado["tentativas"] += 1
            def reachable(s):    return estado["vivo"]
            def authenticate(s): return True
            def get_state(s, *a, **k): return ST
        rm.Breadcrumb = Intermitente
        # Tempos curtos para o teste não levar minutos. `parado_s` também:
        # depois de uma falha a agenda só reexamina o rádio a cada
        # `parado_s`, então sem encurtá-lo o reencontro nunca chega a ser
        # tentado dentro do teste.
        c = self.col.Coleta({"10.0.0.1": "CA-1"}, reencontro_s=0.3,
                            parado_s=0.3, aviso=lambda t: None)
        th = _th.Thread(target=c.rodar, args=(0,), daemon=True); th.start()
        _t.sleep(1.0)
        self.assertEqual(len(c.amostras), 0, "deveria estar falhando")
        estado["vivo"] = True          # o caminhão saiu de trás da bancada
        _t.sleep(2.0)
        c.parar(); th.join(10)
        self.assertGreater(len(c.amostras), 0,
                           "radio descartado nunca mais foi tentado")

    def test_vizinho_sem_signal_nao_vira_0_dbm(self):
        """O "nunca publicar 0" vazando no caminho AO VIVO.

        `_i()` do parser devolve 0 quando o campo não existe. Um vizinho
        sem `signal` chegava como 0 dBm e GANHAVA a eleição do melhor
        sinal — o laudo saiu com "RSSI mediana 0,16 dBm, 100% dentro do
        requisito", aprovado por uma medida que nunca existiu.
        """
        import time as _t, threading as _th
        ST = ('configuration {\n  saved {\n    general {\n      name: "CA-1"\n'
              '    }\n  }\n}\ngps {\n  gpsSwitch {\n    enabled: true\n  }\n'
              '  gpsPos {\n    gpsTime: 143025.0\n    gpsLat: "1853.6443S"\n'
              '    gpsLong: "04325.8538W"\n  }\n}\n'
              'wireless {\n  name: "wlan0"\n  channel: 157\n  noise: -95\n'
              '  peer {\n    ipv4Address: "10.0.0.90"\n    rssi: 27\n'
              '    signal: -68\n    cost: 5000\n  }\n'
              # este NÃO tem signal: é o que virava 0 dBm
              '  peer {\n    ipv4Address: "10.0.0.91"\n    cost: 9000\n  }\n}\n')

        class F:
            def __init__(s, host, port=None, role=None, password=None): pass
            def reachable(s):    return True
            def authenticate(s): return True
            def get_state(s, *a, **k): return ST
        rm.Breadcrumb = F
        c = self.col.Coleta({"10.0.0.1": "CA-1"}, aviso=lambda t: None)
        th = _th.Thread(target=c.rodar, args=(0,), daemon=True)
        th.start(); _t.sleep(1.0); c.parar(); th.join(10)

        self.assertTrue(c.amostras, "nada foi coletado")
        self.assertEqual(c.amostras[0]["sinal"], -68,
                         "o 0 dBm ganhou a eleição do melhor sinal")
        self.assertFalse([v for v in c.peers if v["sinal"] == 0],
                         "vizinho sem signal virou 0 dBm")

    def test_vizinho_ganha_nome_e_a_erb_e_reconhecida(self):
        # O State.Peer não traz nome. Com o IP no lugar do nome, a eleição
        # da melhor ERB/ERM — que reconhece infraestrutura PELO NOME —
        # nunca achava nenhuma, e o mapa ao vivo saía com o melhor vizinho
        # de qualquer tipo. Aqui o caminhão encostado (-45) é mais forte
        # que a ERB (-70): o laudo tem de ficar com a ERB.
        c = self.col.Coleta({"10.0.0.1": "CA-1"}, aviso=lambda t: None,
                            malha={"10.0.0.2": {"nome": "CA-2", "serial": 2}})
        d = {"sistema": {"gps_lat": -18.9, "gps_lon": -43.4, "gps_time": 1.0},
             "radios": [{"freq": 5785, "canal": 157, "ruido": -95, "peers": [
                 {"ip": "10.0.0.2", "sinal": -45, "snr": 50, "custo": 3000,
                  "encap": 2},
                 {"ip": "10.188.96.90", "sinal": -70, "snr": 25,
                  "custo": 9000, "encap": 90}]}],
             "_trace": None}
        am, viz = c._amostra("10.0.0.1", d, 0.0)
        self.assertEqual({v["nome"] for v in viz}, {"CA-2", "ERB-07"})
        for v in viz:
            v["ponto"] = 1
        rm.cobertura_disponivel([am], viz)
        self.assertEqual(am["servidor_cob"], "ERB-07")
        self.assertEqual(am["sinal_cob"], -70)
        self.assertTrue(am["cob_e_infra"])

    def test_vizinho_so_com_encap_ganha_nome_pelo_serial(self):
        # ipv4Address é opcional no State.Peer; o encap (sufixo do serial)
        # sempre vem.
        c = self.col.Coleta({"10.0.0.1": "CA-1"}, aviso=lambda t: None,
                            malha={"10.188.97.80": {"nome": "ERM-08 PTP CAM",
                                                    "serial": 128433}})
        self.assertEqual(c._nome_vizinho(None, 128433), "ERM-08 PTP CAM")
        self.assertIsNone(c._nome_vizinho("10.9.9.9", 1))

    def test_diagnostico_grava_o_arquivo_mesmo_sem_conseguir_autenticar(self):
        # A rajant-api chama o `ping` do sistema e não trata a falta dele:
        # o diagnóstico de campo existe para registrar o que deu errado, e
        # não pode sair sem arquivo justamente quando algo dá errado.
        import tempfile
        class SemPing:
            def __init__(s, host=None, port=None, role=None, password=None): pass
            def authenticate(s):
                raise FileNotFoundError("No such file or directory: 'ping'")
        rm.Breadcrumb = SemPing
        alvo = self.col.testar_trace("10.0.0.1", pasta=tempfile.mkdtemp(),
                                     aviso=lambda t: None)
        txt = alvo.read_text(encoding="utf-8")
        self.assertIn("autenticação — FALHOU", txt)
        self.assertIn("ping", txt)

    def test_coleta_traz_snr_e_ruido(self):
        # Estavam fixos em None: as duas grandezas sumiam do KMZ e do PPT
        # por falta de dado, não por não existirem no rádio.
        import time as _t, threading as _th
        ST = ('configuration {\n  saved {\n    general {\n      name: "CA-1"\n'
              '    }\n  }\n}\ngps {\n  gpsSwitch {\n    enabled: true\n  }\n'
              '  gpsPos {\n    gpsTime: 143025.0\n    gpsLat: "1853.6443S"\n'
              '    gpsLong: "04325.8538W"\n  }\n}\n'
              'wireless {\n  name: "wlan0"\n  channel: 157\n  noise: -95\n'
              '  peer {\n    ipv4Address: "10.0.0.90"\n    rssi: 27\n'
              '    signal: -68\n    cost: 5000\n    rate: 650\n  }\n}\n')

        class F:
            def __init__(s, host, port=None, role=None, password=None): pass
            def reachable(s):    return True
            def authenticate(s): return True
            def get_state(s, *a, **k): return ST
        rm.Breadcrumb = F
        c = self.col.Coleta({"10.0.0.1": "CA-1"}, aviso=lambda t: None)
        th = _th.Thread(target=c.rodar, args=(0,), daemon=True)
        th.start(); _t.sleep(1.0); c.parar(); th.join(10)

        a = c.amostras[0]
        self.assertEqual(a["ruido"], -95, "ruído do rádio não foi aproveitado")
        self.assertIsNotNone(a["snr"], "SNR ficou None")
        # O custo que o rádio manda não entra na amostra: o laudo não usa.
        self.assertFalse([k for k in a if "custo" in k or k.startswith("enl_")])
        # É o que faz SNR e ruído virarem aba no KMZ e slide no PPT.
        self.assertEqual(set(rm.campos_com_medicao(c.amostras)),
                         {"snr", "ruido"})
        # O RSSI do laudo e `sinal_cob`, e na coleta ao vivo ele nasce do
        # mesmo passo do arquivo: `cobertura_disponivel` sobre os
        # vizinhos lidos. Sem esta chamada o mapa sai sem a camada
        # principal, que foi como o KMZ ficou sem SNR e ruido antes.
        rm.cobertura_disponivel(c.amostras, c.peers)
        self.assertIn("sinal_cob", rm.campos_com_medicao(c.amostras))
        self.assertEqual(c.amostras[0]["sinal_cob"], -68)

    def test_motivo_da_falha_chega_a_tela(self):
        # Um contador de falhas subindo sem motivo escondeu a troca de
        # argumentos por quase uma hora.
        import time as _t, threading as _th
        linhas = []

        class Recusa:
            def __init__(s, host, port=None, role=None, password=None): pass
            def reachable(s): return False
            def authenticate(s): return False
            def get_state(s, *a, **k): raise AssertionError("nao deveria chegar")
        rm.Breadcrumb = Recusa
        c = self.col.Coleta({"10.0.0.1": "CA-1"}, aviso=linhas.append)
        th = _th.Thread(target=c.rodar, args=(0,), daemon=True)
        th.start(); _t.sleep(1.0); c.parar(); th.join(10)

        self.assertGreater(c.n_falhas, 0)
        texto = " ".join(linhas)
        self.assertIn("falha em CA-1", texto, f"motivo nao apareceu: {linhas}")
        self.assertTrue(c.motivos, "nenhum motivo foi registrado")

    def test_relatorios_saem_da_coleta(self):
        import tempfile, shutil
        c = self._rodar(segundos=4.0)
        tmp = Path(tempfile.mkdtemp())
        try:
            feitos = self.col.gravar_e_gerar(c, str(tmp), aviso=lambda t: None)
            self.assertTrue(feitos)
            self.assertTrue(all(f.exists() for f in feitos))
            self.assertTrue(any(f.suffix == ".xlsx" for f in feitos))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestJanelaCabeNaTela(unittest.TestCase):
    """A janela de verdade, medida numa tela de 1366×768 — a do notebook
    de campo. Na v16 a lista de equipamentos ficou com 1 px: nenhum rádio
    à vista para marcar. Pulado sem tkinter ou sem tela; em Linux, rode
    com xvfb-run."""

    @classmethod
    def setUpClass(cls):
        try:
            import tkinter  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("sem tkinter")
        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
            raise unittest.SkipTest("sem tela")
        if rm.Breadcrumb is None:
            raise unittest.SkipTest("sem rajant-api, a aba de coleta não monta")

    def _medir(self, escala):
        import tkinter as tk
        from tkinter import ttk
        import site_survey
        med = {}

        def medir(jan):
            jan.update()
            achados = []
            def anda(w):
                for c in w.winfo_children():
                    achados.append(c); anda(c)
            anda(jan)
            arv = [w for w in achados if isinstance(w, ttk.Treeview)
                   and "vizinhos" in w["columns"]][0]
            for k in range(53):
                arv.insert("", "end", iid=f"i{k}",
                           values=("", f"CA-10{k:02d}", f"10.0.0.{k}", "sim", 4, ""))
            jan.update()
            alt = arv.winfo_height()
            med["linhas"] = sum(1 for k in range(53)
                                if arv.bbox(f"i{k}")
                                and arv.bbox(f"i{k}")[1] + arv.bbox(f"i{k}")[3] <= alt)
            med["cortados"] = [
                b.cget("text") for b in achados if isinstance(b, ttk.Button)
                and b.winfo_ismapped() and b.winfo_width() < b.winfo_reqwidth()]
            jan.destroy()

        antes = (tk.Misc.winfo_screenwidth, tk.Misc.winfo_screenheight,
                 tk.Tk.state, tk.Tk.mainloop, tk.Tk.__init__)
        init = tk.Tk.__init__
        def novo(self, *a, **k):
            init(self, *a, **k)
            self.tk.call("tk", "scaling", escala * 96 / 72)
        try:
            tk.Misc.winfo_screenwidth = lambda self: 1366
            tk.Misc.winfo_screenheight = lambda self: 768
            tk.Tk.state = lambda self, *a: "normal"   # sem maximizar
            tk.Tk.mainloop = medir
            tk.Tk.__init__ = novo
            site_survey.main()
        finally:
            (tk.Misc.winfo_screenwidth, tk.Misc.winfo_screenheight,
             tk.Tk.state, tk.Tk.mainloop, tk.Tk.__init__) = antes
        return med

    def test_lista_de_equipamentos_aparece_em_768(self):
        for escala in (1.0, 1.25):
            with self.subTest(escala=escala):
                m = self._medir(escala)
                self.assertGreaterEqual(m["linhas"], 6, m)

    def test_nenhum_botao_cortado_em_768(self):
        for escala in (1.0, 1.25):
            with self.subTest(escala=escala):
                self.assertEqual(self._medir(escala)["cortados"], [])


class TestJanelaUnica(unittest.TestCase):
    """A janela junta coleta e arquivos; a lógica fica fora dela."""

    def test_site_survey_importa_sem_abrir_janela(self):
        # Importar não pode abrir tela nem exigir tkinter: é o que
        # permite testar o resto sem display.
        import subprocess, sys as _s
        r = subprocess.run(
            [_s.executable, "-c",
             "import sys; sys.argv=['x'];"
             "sys.path.insert(0, %r);" % str(Path(__file__).resolve().parent)
             + "import site_survey; print('ok')"],
            capture_output=True, text=True, timeout=90)
        self.assertIn("ok", r.stdout, r.stderr[-600:])

    def test_verificar_nao_abre_janela_e_devolve_codigo(self):
        # É o que o build usa para PROVAR que o exe funciona. Sem isto, a
        # única forma de saber era dar duplo clique — e se falhasse, o
        # console fechava no mesmo instante: virava "não abre", sem pista.
        import subprocess, sys as _s
        aqui = str(Path(__file__).resolve().parent)
        r = subprocess.run(
            [_s.executable, "site_survey.py", "--verificar"],
            capture_output=True, text=True, timeout=120, cwd=aqui)
        self.assertIn("Verificação do site_survey", r.stdout, r.stderr[-500:])
        # Sem tkinter tem de FALHAR, não passar calado: é exatamente o
        # caso que fazia o exe fechar sozinho.
        try:
            import tkinter  # noqa: F401
            esperado = 0
        except ImportError:
            esperado = 1
        self.assertEqual(r.returncode, esperado, r.stdout[-500:])

    def test_erro_de_partida_vai_para_arquivo(self):
        # Console de exe fecha no instante em que o programa termina. Se
        # o motivo não for para o disco, o usuário fica sem nada.
        fonte = (Path(__file__).resolve().parent / "site_survey.py").read_text(
            encoding="utf-8")
        self.assertIn("site_survey_erro.txt", fonte)
        # Congelado, __file__ aponta para o pacote temporário; o arquivo
        # tem de ir para a pasta do EXE, que é a que o usuário enxerga.
        self.assertTrue('"frozen"' in fonte or "'frozen'" in fonte,
                        "erro iria para a pasta errada quando congelado")
        # Os módulos chamam sys.exit(1) quando falta dependência, e
        # SystemExit não é Exception: com `except Exception` o processo
        # morria antes de gravar o arquivo. Foi assim que um
        # prometheus_client faltando no exe virou "não abre".
        self.assertIn("except BaseException", fonte,
                      "sys.exit no import escaparia do tratamento de erro")

    def test_verificar_nunca_espera_tecla(self):
        # O build roda `--verificar` de dentro do .bat. Um input() ali
        # penduraria a compilação para sempre, sem ninguém para apertar.
        import subprocess, sys as _s, tempfile, shutil
        aqui = Path(__file__).resolve().parent
        tmp = Path(tempfile.mkdtemp())
        erro = aqui / "site_survey_erro.txt"
        if erro.exists(): erro.unlink()
        try:
            cod = (
                "import sys\n"
                "class _Nao:\n"
                "    def find_spec(self, n, c=None, a=None):\n"
                "        if n == 'openpyxl':\n"
                "            raise ImportError('bloqueado')\n"
                "        return None\n"
                "sys.meta_path.insert(0, _Nao())\n"
                f"sys.path.insert(0, {str(aqui)!r})\n"
                "sys.argv = ['site_survey', '--verificar']\n"
                "import site_survey\n")
            # Sem timeout generoso isto passaria por engano num ambiente
            # onde stdin já não é tty; o que se testa é que NÃO pendura.
            r = subprocess.run([_s.executable, "-c", cod],
                               capture_output=True, text=True, timeout=60,
                               cwd=str(tmp))
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Pressione ENTER", r.stdout)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            if erro.exists(): erro.unlink()

    def test_sys_exit_no_import_ainda_grava_o_erro(self):
        import subprocess, sys as _s, tempfile, shutil
        aqui = Path(__file__).resolve().parent
        tmp = Path(tempfile.mkdtemp())
        # Rodando como script o arquivo vai para a pasta do .py; dentro do
        # exe, para a pasta do executável (ver _pasta_do_exe). O que se
        # afirma aqui é que ele é GRAVADO, não onde.
        erro = aqui / "site_survey_erro.txt"
        if erro.exists(): erro.unlink()
        try:
            # Bloqueia openpyxl, que o motor_survey importa no topo.
            cod = (
                "import sys\n"
                "class _Nao:\n"
                "    def find_spec(self, n, c=None, a=None):\n"
                "        if n == 'openpyxl':\n"
                "            raise ImportError('bloqueado')\n"
                "        return None\n"
                "sys.meta_path.insert(0, _Nao())\n"
                f"sys.path.insert(0, {str(aqui)!r})\n"
                "import site_survey\n")
            r = subprocess.run([_s.executable, "-c", cod],
                               capture_output=True, text=True, timeout=120,
                               cwd=str(tmp), input="\n")
            self.assertNotEqual(r.returncode, 0)
            self.assertTrue(erro.exists(),
                            f"nao gravou o motivo:\n{(r.stdout+r.stderr)[-400:]}")
            self.assertIn("pip install", erro.read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            if erro.exists(): erro.unlink()

    def test_nenhum_exclude_do_spec_quebra_o_programa(self):
        """Excluir do exe um módulo que é importado no topo quebra tudo.

        Aconteceu de verdade: `prometheus_client` entrou nos excludes
        porque este exe não expõe /metrics — mas o rajant_monitor o
        importa no import do módulo e SAI se faltar. O cliente recebeu

            ERRO: pip install prometheus-client

        com o pacote instalado na máquina; ele só não estava DENTRO do
        exe. E como o console fecha sozinho, o sintoma foi "não abre".

        Aqui cada nome da lista de excludes é bloqueado de verdade e se
        confere que o site_survey ainda importa.
        """
        import ast, subprocess, sys as _s
        aqui = Path(__file__).resolve().parent
        spec = (aqui / "build" / "site_survey.spec").read_text(encoding="utf-8")
        # O .spec não é importável (o PyInstaller injeta Analysis e cia.),
        # então lê-se a lista pelo AST em vez de executar o arquivo.
        alvo = None
        for no in ast.walk(ast.parse(spec)):
            if isinstance(no, ast.keyword) and no.arg == "excludes":
                alvo = [e.value for e in no.value.elts
                        if isinstance(e, ast.Constant)]
        self.assertTrue(alvo, "não achei a lista de excludes no .spec")

        bloqueio = (
            "import sys\n"
            "class _Nao:\n"
            "    def find_module(self, nome, caminho=None):\n"
            "        if nome == %r or nome.startswith(%r + '.'):\n"
            "            raise ImportError('bloqueado pelo teste: ' + nome)\n"
            "        return None\n"
            "    def find_spec(self, nome, caminho=None, alvo=None):\n"
            "        return self.find_module(nome, caminho)\n"
            "sys.meta_path.insert(0, _Nao())\n"
            "sys.path.insert(0, %r)\n"
            "import site_survey\n"
            "print('IMPORTOU')\n")
        for nome in alvo:
            r = subprocess.run(
                [_s.executable, "-c", bloqueio % (nome, nome, str(aqui))],
                capture_output=True, text=True, timeout=120, cwd=str(aqui))
            self.assertIn("IMPORTOU", r.stdout,
                          f"excluir '{nome}' do exe impede o programa de "
                          f"abrir:\n{(r.stdout + r.stderr)[-400:]}")

    def test_janela_nasce_cabendo_na_tela(self):
        # 820 px de altura fixa numa tela de 768 jogou o rodapé — com os
        # botões de Iniciar e Parar — para fora do monitor, e o programa
        # ficou sem como ser usado.
        fonte = (Path(__file__).resolve().parent / "site_survey.py").read_text(
            encoding="utf-8")
        self.assertIn("winfo_screenheight", fonte,
                      "a janela voltou a ter altura fixa")
        self.assertNotIn('jan.geometry("1200x820")', fonte)
        self.assertIn("jan.minsize", fonte)

    def test_rodape_e_reservado_antes_do_notebook_expandir(self):
        """`pack` serve quem chega primeiro.

        Um Notebook com expand=True empacotado antes do rodapé toma a
        janela inteira e espreme o resto até sumir. A ordem no código é
        a garantia — não há como afirmar isso sem display.
        """
        fonte = (Path(__file__).resolve().parent / "site_survey.py").read_text(
            encoding="utf-8")
        for antes, depois, oquê in (
                ('rod.pack(side="bottom"', 'nb.pack(fill="both", expand=True',
                 "rodapé (Salvar em / KMZ / PPT / Excel)"),
                ('txt.pack(side="bottom"', 'nb.pack(fill="both", expand=True',
                 "registro de andamento"),
                ('baixo.pack(side="bottom"', 'qd.pack(fill="both", expand=True',
                 "botões de Iniciar e Parar")):
            i, j = fonte.find(antes), fonte.find(depois)
            self.assertGreater(i, -1, f"sumiu: {antes}")
            self.assertGreater(j, -1, f"sumiu: {depois}")
            self.assertLess(i, j, f"{oquê} pode ser empurrado para fora da tela")

    def test_controles_da_coleta_ficam_no_bloco_reservado(self):
        # Se voltarem para `ab_col`, a lista de equipamentos volta a poder
        # empurrá-los para fora.
        fonte = (Path(__file__).resolve().parent / "site_survey.py").read_text(
            encoding="utf-8")
        self.assertIn("l3 = ttk.Frame(baixo)", fonte,
                      "os botões de Iniciar/Parar sairam do bloco reservado")
        self.assertIn('b_ini = ttk.Button(l3, text="Iniciar coleta"', fonte)
        self.assertIn("lc = ttk.Frame(l3)", fonte)

    def test_ha_um_unico_gerador_de_executavel(self):
        # Dois .bat e dois .spec na mesma pasta geravam dois exes, e a
        # duvida de qual abrir.
        b = Path(__file__).resolve().parent / "build"
        specs = sorted(p.name for p in b.glob("*.spec"))
        self.assertNotIn("survey_meshmapper.spec", specs,
                         f"voltou a haver dois exes de survey: {specs}")
        self.assertFalse((b / "gerar_exe_survey.bat").exists())

    def test_a_logica_nao_mora_na_janela(self):
        # Se a coleta voltar para dentro do arquivo da interface, ela
        # deixa de ser testável sem display.
        fonte = (Path(__file__).resolve().parent / "site_survey.py").read_text(
            encoding="utf-8")
        self.assertNotIn("class Coleta", fonte)
        self.assertNotIn("def descobrir_malha", fonte)



# ══════════════════════════════════════════════════════════════════
# ÁREAS DEMARCADAS (pedido de 26/10/2026)
# ══════════════════════════════════════════════════════════════════
_LAT0, _LON0 = -18.921, -43.4300
_KX = 111320 * __import__("math").cos(__import__("math").radians(_LAT0))


def _captura_sintetica(n=150, passo_m=15.0):
    """Captura do MeshMapper ao longo de uma estrada reta para leste: um
    ponto a cada `passo_m`, 5 s entre eles. O RSSI das ERM cai de -60 a
    -85 dBm a cada 50 pontos."""
    import json as _j, copy as _c, math as _m
    base = _j.loads((Path(__file__).resolve().parent / "exemplos"
                     / "meshmapper_exemplo.json").read_text(encoding="utf-8"))
    p0 = base["points"][0]
    pts = []
    for k in range(n):
        p = _c.deepcopy(p0)
        p["unixTimeStamp"] = 1789055967849 + k * 5000
        p["gpsLat"] = _LAT0 + 0.00002 * _m.sin(k / 9)
        p["gpsLong"] = _LON0 + k * passo_m / _KX
        v = -60 - int(25 * (k % 50) / 50)
        for w in p["wlanPeers"].values():
            for q in w:
                if q["name"].startswith("ERM"):
                    q["signal"] = v; q["rssi"] = v + 95
        p["traceInfo"]["path"]["signal"] = v - 3
        p["traceInfo"]["path"]["rssi"] = v + 92
        pts.append(p)
    base["points"] = pts
    return base


def _caixa_kml(nome, x0, x1, buraco=None, meia_altura=0.0005, tag="Polygon"):
    """Placemark de um retângulo entre x0 e x1 metros a leste da origem."""
    lo0, lo1 = _LON0 + x0 / _KX, _LON0 + x1 / _KX
    la0, la1 = _LAT0 - meia_altura, _LAT0 + meia_altura
    c = f"{lo0},{la0},0 {lo1},{la0},0 {lo1},{la1},0 {lo0},{la1},0 {lo0},{la0},0"
    if tag == "LineString":
        return (f"<Placemark><name>{nome}</name><LineString><coordinates>{c}"
                f"</coordinates></LineString></Placemark>")
    dentro = ""
    if buraco:
        b0, b1 = _LON0 + buraco[0] / _KX, _LON0 + buraco[1] / _KX
        y0, y1 = la0 + 0.0001, la1 - 0.0001
        dentro = (f"<innerBoundaryIs><LinearRing><coordinates>{b0},{y0},0 "
                  f"{b1},{y0},0 {b1},{y1},0 {b0},{y1},0 {b0},{y0},0"
                  f"</coordinates></LinearRing></innerBoundaryIs>")
    return (f"<Placemark>" + (f"<name>{nome}</name>" if nome else "")
            + f"<Polygon><outerBoundaryIs><LinearRing><coordinates>{c}"
              f"</coordinates></LinearRing></outerBoundaryIs>{dentro}"
              f"</Polygon></Placemark>")


def _kml(*placemarks, ns="http://www.opengis.net/kml/2.2"):
    xmlns = f' xmlns="{ns}"' if ns else ""
    return (f'<?xml version="1.0" encoding="UTF-8"?><kml{xmlns}><Document>'
            f'<name>Áreas</name><Folder><name>Mina</name>{"".join(placemarks)}'
            f'</Folder></Document></kml>')


def _gravar_areas(pasta, *placemarks, kmz=True, **kw):
    import zipfile
    pasta = Path(pasta)
    if kmz:
        alvo = pasta / "areas.kmz"
        with zipfile.ZipFile(alvo, "w") as z:
            z.writestr("doc.kml", _kml(*placemarks, **kw))
    else:
        alvo = pasta / "areas.kml"
        alvo.write_text(_kml(*placemarks, **kw), encoding="utf-8")
    return str(alvo)


# Duas áreas na estrada: Cava Norte (0–700 m, com um buraco de 300 a
# 360 m) e Britagem (900–1600 m). Com um ponto a cada 15 m de 0 a 2235 m:
# 43 na Cava, 47 na Britagem e 60 fora.
_AREAS_PADRAO = (("Cava Norte", -20, 700, (300, 360)), ("Britagem", 900, 1600, None))


class TestAreasDemarcadas(unittest.TestCase):
    """O laudo por área: polígonos do Google Earth, a leitura de fora
    descartada, e KMZ, PPT e Excel separados por área."""

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)

    def _areas(self, **kw):
        return _gravar_areas(self.tmp, *[_caixa_kml(n, a, b, h)
                                         for n, a, b, h in _AREAS_PADRAO], **kw)

    def _captura(self, nome="captura.json", **kw):
        import json as _j
        alvo = self.tmp / nome
        alvo.write_text(_j.dumps(_captura_sintetica(**kw)), encoding="utf-8")
        return str(alvo)

    # ── leitura do arquivo ──
    def test_le_kmz_com_nome_buraco_e_ordem(self):
        ar = rm.ler_areas(self._areas())
        self.assertEqual([a["nome"] for a in ar], ["Cava Norte", "Britagem"])
        self.assertEqual(len(ar[0]["poligonos"][0]["buracos"]), 1)
        self.assertEqual(ar[0]["arquivo"], "areas.kmz")
        # Anel sem o ponto repetido de fechamento.
        self.assertEqual(len(ar[1]["poligonos"][0]["externo"]), 4)

    def test_le_kml_solto_e_kml_antigo_sem_namespace_novo(self):
        for ns in ("http://earth.google.com/kml/2.1", None):
            ar = rm.ler_areas(_gravar_areas(
                self.tmp, _caixa_kml("A", 0, 100), kmz=False, ns=ns))
            self.assertEqual([a["nome"] for a in ar], ["A"])

    def test_mesmo_nome_vira_uma_area_em_duas_partes(self):
        ar = rm.ler_areas(_gravar_areas(
            self.tmp, _caixa_kml("Pátio", 0, 100), _caixa_kml("Pátio ", 500, 600),
            _caixa_kml("Outra", 200, 300)))
        self.assertEqual([a["nome"] for a in ar], ["Pátio", "Outra"])
        self.assertEqual(len(ar[0]["poligonos"]), 2)
        self.assertEqual(rm.area_do_ponto(ar, _LAT0, _LON0 + 550 / _KX), "Pátio")

    def test_poligono_sem_nome_ganha_nome(self):
        ar = rm.ler_areas(_gravar_areas(self.tmp, _caixa_kml("", 0, 100)))
        self.assertEqual(ar[0]["nome"], "Área 1")

    def test_caminho_fechado_vale_e_aberto_nao(self):
        ar = rm.ler_areas(_gravar_areas(
            self.tmp, _caixa_kml("Fechado", 0, 100, tag="LineString")))
        self.assertEqual([a["nome"] for a in ar], ["Fechado"])
        aberto = ('<Placemark><name>Aberto</name><LineString><coordinates>'
                  f'{_LON0},{_LAT0},0 {_LON0 + 0.001},{_LAT0},0 '
                  f'{_LON0 + 0.001},{_LAT0 + 0.001},0</coordinates>'
                  '</LineString></Placemark>')
        with self.assertRaises(RuntimeError) as ctx:
            rm.ler_areas(_gravar_areas(self.tmp, aberto))
        self.assertIn("Adicionar polígono", str(ctx.exception))

    def test_arquivo_sem_poligono_ou_invalido_explica(self):
        with self.assertRaises(RuntimeError):
            rm.ler_areas(_gravar_areas(self.tmp))
        ruim = self.tmp / "ruim.kml"; ruim.write_text("<kml><Document>", "utf-8")
        with self.assertRaises(RuntimeError):
            rm.ler_areas(str(ruim))
        with self.assertRaises(RuntimeError):
            rm.ler_areas(str(self.tmp / "nao_existe.kmz"))

    # ── ponto na área ──
    def test_ponto_dentro_fora_e_no_buraco(self):
        ar = rm.ler_areas(self._areas())
        lon = lambda x: _LON0 + x / _KX
        self.assertEqual(rm.area_do_ponto(ar, _LAT0, lon(100)), "Cava Norte")
        self.assertIsNone(rm.area_do_ponto(ar, _LAT0, lon(330)))     # buraco
        self.assertIsNone(rm.area_do_ponto(ar, _LAT0, lon(800)))     # entre
        self.assertEqual(rm.area_do_ponto(ar, _LAT0, lon(1000)), "Britagem")
        self.assertIsNone(rm.area_do_ponto(ar, _LAT0 + 0.001, lon(100)))
        self.assertIsNone(rm.area_do_ponto(ar, None, None))

    def test_sobreposicao_fica_com_a_primeira_do_arquivo(self):
        ar = rm.ler_areas(_gravar_areas(
            self.tmp, _caixa_kml("Primeira", 0, 200), _caixa_kml("Segunda", 100, 300)))
        am = [{"radio": "X", "lat": _LAT0, "lon": _LON0 + 150 / _KX}]
        dentro, _, info = rm.separar_por_area(am, None, ar)
        self.assertEqual(dentro[0]["area"], "Primeira")
        self.assertEqual(info["sobrepostas"], 1)

    def test_separar_descarta_fora_e_renumera_vizinhos(self):
        ar = rm.ler_areas(self._areas())
        lon = lambda x: _LON0 + x / _KX
        am = [{"radio": "X", "lat": _LAT0, "lon": lon(x)} for x in (100, 800, 1000)]
        pr = [{"ponto": k, "nome": f"v{k}"} for k in (1, 2, 3)]
        dentro, pr2, info = rm.separar_por_area(am, pr, ar)
        self.assertEqual([a["area"] for a in dentro], ["Cava Norte", "Britagem"])
        self.assertEqual([(p["ponto"], p["nome"]) for p in pr2], [(1, "v1"), (2, "v3")])
        self.assertEqual((info["lidas"], info["fora"]), (3, 1))
        self.assertNotIn("area", am[0], "a lista de entrada não muda")
        # Sem áreas, tudo como veio.
        self.assertIs(rm.separar_por_area(am, pr, None)[0], am)

    # ── importação e banco ──
    def test_importar_descarta_fora_e_grava_a_area(self):
        ar = rm.ler_areas(self._areas())
        con = rm.banco(str(self.tmp / "s.db"))
        try:
            sid, sv, am, pr, _ = rm.importar_meshmapper_varios(
                [self._captura()], con=con, areas=ar)
            self.assertEqual(len(am), 90)
            info = rm.areas_do_survey(sv)
            self.assertEqual((info["lidas"], info["fora"]), (150, 60))
            self.assertEqual(info["ordem"], ["Cava Norte", "Britagem"])
            self.assertEqual(info["por_area"], {"Cava Norte": 43, "Britagem": 47})
            # No banco: a área de cada amostra e o registro do survey, que
            # é de onde o PPT lê.
            do_banco = rm.survey_amostras(con, sid)
            self.assertEqual({a["area"] for a in do_banco}, {"Cava Norte", "Britagem"})
            self.assertEqual(rm.areas_do_survey(rm.survey_obter(con, sid))["fora"], 60)
        finally:
            con.close()

    def test_tudo_fora_das_areas_e_erro_claro(self):
        ar = rm.ler_areas(_gravar_areas(self.tmp, _caixa_kml("Longe", 50000, 50100)))
        con = rm.banco(str(self.tmp / "s.db"))
        try:
            with self.assertRaises(RuntimeError) as ctx:
                rm.importar_meshmapper_varios([self._captura()], con=con, areas=ar)
            self.assertIn("dentro das áreas", str(ctx.exception))
        finally:
            con.close()

    def test_banco_antigo_ganha_as_colunas(self):
        import sqlite3
        cam = str(self.tmp / "velho.db")
        c = sqlite3.connect(cam)
        c.executescript("CREATE TABLE survey (id INTEGER PRIMARY KEY, nome TEXT, "
                        "inicio REAL, criado_em REAL);"
                        "CREATE TABLE amostra (survey_id INTEGER, radio TEXT, ts REAL);")
        c.close()
        con = rm.banco(cam)
        try:
            self.assertIn("areas", {r["name"] for r in con.execute("PRAGMA table_info(survey)")})
            self.assertIn("area", {r["name"] for r in con.execute("PRAGMA table_info(amostra)")})
        finally:
            con.close()

    # ── relatórios ──
    def _gerar(self, areas="padrao"):
        import sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        if areas == "padrao":
            areas = self._areas()
        return sm.gerar([self._captura()], str(self.tmp / "saida"),
                        aviso=lambda t: None, areas=areas)

    def _doc_kml(self, feitos):
        import zipfile
        k = [f for f in feitos if f.suffix == ".kmz"][0]
        z = zipfile.ZipFile(k)
        return z, z.read("doc.kml").decode("utf-8")

    def test_kmz_tem_uma_pasta_por_area_em_cada_aba(self):
        from xml.etree import ElementTree as ET
        NS = "{http://www.opengis.net/kml/2.2}"
        z, doc = self._doc_kml(self._gerar())
        raiz = ET.fromstring(doc).find(NS + "Document")
        grandeza = [f for f in raiz.findall(NS + "Folder")
                    if f.find(NS + "name").text == "Grandeza"][0]
        abas = grandeza.findall(NS + "Folder")
        self.assertTrue(abas)
        for aba in abas:
            sub = [f.find(NS + "name").text for f in aba.findall(NS + "Folder")]
            self.assertEqual(sub, ["Cava Norte (43)", "Britagem (47)"], sub)
            for f in aba.findall(NS + "Folder"):
                self.assertTrue(f.findall(NS + "GroundOverlay"),
                                "área sem mapa de calor")
        nomes = z.namelist()
        self.assertIn("files/calor_sinal_cob_area1.png", nomes)
        self.assertIn("files/calor_sinal_cob_area2.png", nomes)

    def test_kmz_tem_a_pasta_areas_com_contorno_e_numeros(self):
        z, doc = self._doc_kml(self._gerar())
        self.assertIn("<name>Áreas (2)</name>", doc)
        self.assertEqual(doc.count("<styleUrl>#area</styleUrl>"), 2)
        self.assertEqual(doc.count("<innerBoundaryIs>"), 1)       # o buraco
        self.assertIn("43 amostras", doc)
        self.assertIn("60 de 150 leituras fora das áreas", doc)

    def test_calor_da_area_e_recortado_no_poligono(self):
        import io as _io, numpy as np
        from PIL import Image
        ar = rm.ler_areas(self._areas())
        sv, am, pr = rm.ler_meshmapper(self._captura())
        rm.cobertura_disponivel(am, pr)
        dentro, _, _ = rm.separar_por_area(am, pr, ar)
        cava = [a for a in dentro if a["area"] == "Cava Norte"]
        png, (n_, s_, l_, o_), _ = rm.calor_por_faixas(
            cava, "sinal_cob", mascara=ar[0]["poligonos"])
        img = np.array(Image.open(_io.BytesIO(png)).convert("RGBA"))
        def alfa(x_m):
            lon = _LON0 + x_m / _KX
            c = int((lon - o_) / (l_ - o_) * (img.shape[1] - 1))
            l = int((n_ - _LAT0) / (n_ - s_) * (img.shape[0] - 1))
            return img[l, c, 3]
        self.assertGreater(alfa(150), 100)          # medido, dentro
        self.assertEqual(alfa(330), 0)              # no buraco
        # Sem a máscara, o buraco sai pintado: é ela que recorta.
        png2, cx2, _ = rm.calor_por_faixas(cava, "sinal_cob")
        img2 = np.array(Image.open(_io.BytesIO(png2)).convert("RGBA"))
        n2, s2, l2, o2 = cx2
        c = int((_LON0 + 330 / _KX - o2) / (l2 - o2) * (img2.shape[1] - 1))
        l = int((n2 - _LAT0) / (n2 - s2) * (img2.shape[0] - 1))
        self.assertGreater(img2[l, c, 3], 0)

    def _ppt(self, feitos):
        from pptx import Presentation
        return Presentation([f for f in feitos if f.suffix == ".pptx"][0])

    @staticmethod
    def _titulo(sl):
        return rm._titulo_do_slide(sl)

    def test_ppt_tem_resumo_e_secao_por_area(self):
        p = self._ppt(self._gerar())
        tits = [self._titulo(s) for s in p.slides]
        self.assertIn("Resumo por área", tits)
        i_cava, i_brit = tits.index("Cava Norte"), tits.index("Britagem")
        self.assertLess(i_cava, i_brit)
        entre = tits[i_cava + 1:i_brit]
        self.assertTrue(entre and all(t.startswith("Cava Norte · ") for t in entre), entre)
        # Sem páginas do survey inteiro: com áreas, a grandeza é por área.
        self.assertFalse([t for t in tits if t.startswith("Intensidade de Sinal")])
        texto = " ".join(sh.text_frame.text for s in p.slides for sh in s.shapes
                         if sh.has_text_frame)
        self.assertIn("60 de 150 leituras", texto)

    def test_indice_geral_leva_as_areas_e_a_area_leva_as_paginas(self):
        p = self._ppt(self._gerar())
        slides = list(p.slides)
        por_id = {s.slide_id: s for s in slides}
        def links(sl):
            out = []
            for sh in sl.shapes:
                if not sh.has_text_frame: continue
                rel = sh.click_action.target_slide if sh.click_action else None
                if rel is not None:
                    out.append((sh.text_frame.text.strip(), rel.slide_id))
            return out
        indice = slides[1]
        self.assertEqual(self._titulo(indice), "Índice")
        alvos = [self._titulo(por_id[i]) for _, i in links(indice)]
        self.assertIn("Cava Norte", alvos)
        self.assertIn("Resumo por área", alvos)
        self.assertFalse([a for a in alvos if " · " in a],
                         "página de área no índice geral")
        cava = [s for s in slides if self._titulo(s) == "Cava Norte"][0]
        pags = [self._titulo(por_id[i]) for t, i in links(cava) if t.startswith("›")]
        self.assertTrue(pags and all(t.startswith("Cava Norte · ") for t in pags), pags)
        # A página da área volta à área e ao índice.
        pag = [s for s in slides if self._titulo(s).startswith("Cava Norte · ")][0]
        volta = dict(links(pag))
        self.assertEqual(volta.get("◂ ÁREA"), cava.slide_id)
        self.assertEqual(volta.get("◂ ÍNDICE"), indice.slide_id)

    def test_moldura_da_area_aponta_pasta_que_existe_no_kmz(self):
        import re as _re
        feitos = self._gerar()
        _, doc = self._doc_kml(feitos)
        p = self._ppt(feitos)
        molduras = 0
        for s in p.slides:
            for sh in s.shapes:
                if sh.has_text_frame and "COLAR AQUI" in sh.text_frame.text:
                    m = _re.search(r"pasta: (.+?)\s+·", sh.text_frame.text)
                    self.assertIsNotNone(m, sh.text_frame.text)
                    self.assertIn(f"<name>{m.group(1)} (", doc)
                    molduras += 1
        self.assertGreaterEqual(molduras, 4)

    def test_excel_tem_area_por_amostra_e_aba_por_area(self):
        import io as _io
        from openpyxl import load_workbook
        x = [f for f in self._gerar() if f.suffix == ".xlsx"][0]
        wb = load_workbook(x)
        self.assertIn("Por Área", wb.sheetnames)
        linhas = [r for r in wb["Por Área"].iter_rows(min_row=5, values_only=True)
                  if r and r[0]]
        self.assertEqual({r[0] for r in linhas}, {"Cava Norte", "Britagem"})
        cab = [c.value for c in wb["Amostras"][4]]
        self.assertIn("Área", cab)

    def test_sem_areas_tudo_como_antes(self):
        feitos = self._gerar(areas=[])
        _, doc = self._doc_kml(feitos)
        self.assertNotIn("<name>Áreas (", doc)
        p = self._ppt(feitos)
        tits = [self._titulo(s) for s in p.slides]
        self.assertNotIn("Resumo por área", tits)
        self.assertTrue([t for t in tits if t.startswith("Intensidade de Sinal")])

    def test_areas_do_config_valem_sem_argumento(self):
        cfg = rm.configparser.ConfigParser()
        cfg.read_string(f"[survey]\nareas = {self._areas()}\n")
        self.assertEqual([a["nome"] for a in rm.carregar_areas(None, cfg)],
                         ["Cava Norte", "Britagem"])
        # Lista vazia é "sem áreas" de propósito: não cai no config.
        self.assertIsNone(rm.carregar_areas([], cfg))

    def test_indice_longo_continua_em_outro_slide(self):
        from pptx import Presentation
        p = Presentation()
        for k in range(35):
            rm.slide_anglo(p, f"Página {k + 1}")
        rm._navegacao_anglo(p)
        tits = [self._titulo(s) for s in p.slides]
        # O primeiro slide faz as vezes de capa; os índices vêm logo depois.
        self.assertEqual(tits[1:3], ["Índice (1/2)", "Índice (2/2)"])
        self.assertEqual(tits[3], "Página 2")

    def test_coleta_ao_vivo_nao_se_perde_com_area_ruim(self):
        # A coleta não se refaz: arquivo de áreas com erro, ou tudo fora
        # delas, dá laudo sem áreas — nunca a coleta perdida.
        import sys as _s, types, os
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import coleta_rajant as col
        sv, am, pr = rm.ler_meshmapper(self._captura())
        c = types.SimpleNamespace(amostras=am, peers=pr, nome="t",
                                  inicio=am[0]["ts"], fim=am[-1]["ts"],
                                  trace_destino=None, trace_ok=0)
        longe = _gravar_areas(self.tmp, _caixa_kml("Longe", 50000, 50100))
        ditos = []
        antes = os.getcwd(); os.chdir(self.tmp)
        try:
            feitos = col.gravar_e_gerar(c, str(self.tmp / "saida"),
                                        fazer_ppt=False, fazer_excel=False,
                                        aviso=ditos.append, areas=longe)
        finally:
            os.chdir(antes)
        self.assertTrue(feitos)
        self.assertTrue([d for d in ditos if "laudo sem áreas" in d], ditos)



def _tif_utm(caminho, x0, x1, px=0.5, elipse=True):
    """GeoTIFF RGB em SIRGAS 2000 / UTM 23S (EPSG:31983) cobrindo de x0 a
    x1 metros a leste da origem da estrada sintética, com 30 m de folga.
    `elipse`: dado só numa elipse inscrita (o resto é nodata), como uma
    ortofoto exportada recortada na área."""
    import numpy as np, rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import transform as wt
    lons = [_LON0 + x0 / _KX, _LON0 + x1 / _KX]
    lats = [_LAT0 - 0.0005, _LAT0 + 0.0005]
    xs, ys = wt("EPSG:4326", "EPSG:31983", [lons[0], lons[1], lons[0], lons[1]],
                [lats[0], lats[0], lats[1], lats[1]])
    l, r, b, t = min(xs) - 30, max(xs) + 30, min(ys) - 30, max(ys) + 30
    w, h = int((r - l) / px), int((t - b) / px)
    yy, xx = np.mgrid[0:h, 0:w]
    rgb = np.stack([np.full((h, w), 120, "uint8"), np.full((h, w), 110, "uint8"),
                    np.full((h, w), 90, "uint8")])
    if elipse:
        fora = ((xx - w / 2) / (w / 2.05)) ** 2 + ((yy - h / 2) / (h / 2.05)) ** 2 > 1
        rgb[:, fora] = 0
    with rasterio.open(caminho, "w", driver="GTiff", width=w, height=h, count=3,
                       dtype="uint8", crs="EPSG:31983",
                       transform=from_origin(l, t, px, px),
                       nodata=0 if elipse else None) as d:
        d.write(rgb)
    return str(caminho)


def _tif_graus(caminho, x0, x1, crs="EPSG:4326"):
    """GeoTIFF de uma banda em graus (WGS84), retângulo inteiro com dado."""
    import numpy as np, rasterio
    from rasterio.transform import from_bounds
    o, l = _LON0 + x0 / _KX, _LON0 + x1 / _KX
    w, h = 700, 130
    g = (np.random.RandomState(1).rand(h, w) * 60 + 100).astype("uint8")
    with rasterio.open(caminho, "w", driver="GTiff", width=w, height=h, count=1,
                       dtype="uint8", crs=crs,
                       transform=from_bounds(o, _LAT0 - 0.0006, l, _LAT0 + 0.0006,
                                             w, h)) as d:
        d.write(g, 1)
    return str(caminho)


class TestImagensDasAreas(unittest.TestCase):
    """A imagem de cada área (GeoTIFF): o arquivo é a área, e o programa
    pinta a medição em cima dela — no slide e num GeoTIFF de saída."""

    def setUp(self):
        try:
            import rasterio  # noqa: F401
        except ImportError:
            self.skipTest("rasterio ausente")
        import tempfile, os, shutil
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # O cache das imagens vai para a pasta corrente.
        antes = os.getcwd(); os.chdir(self.tmp)
        self.addCleanup(os.chdir, antes)
        self.cava = _tif_utm(self.tmp / "Cava Norte.tif", -20, 700)
        self.brit = _tif_graus(self.tmp / "Britagem.tif", 900, 1600)

    def _captura(self):
        import json as _j
        alvo = self.tmp / "captura.json"
        alvo.write_text(_j.dumps(_captura_sintetica()), encoding="utf-8")
        return str(alvo)

    # ── a imagem como área ──
    def test_contorno_e_a_parte_da_imagem_com_dado(self):
        a = rm.ler_area_geotiff(self.cava)
        self.assertEqual(a["nome"], "Cava Norte")
        self.assertTrue(a["imagem"].endswith("Cava Norte.tif"))
        lon = lambda x: _LON0 + x / _KX
        self.assertTrue(rm._na_area(a, _LAT0, lon(340)))          # centro
        # Canto do retângulo da imagem: fora da elipse, é nodata.
        s_, n_, o_, l_ = a["caixa_imagem"]
        self.assertFalse(rm._na_area(a, n_ - 1e-6, o_ + 1e-6))
        # O contorno de pixel é simplificado: nada de milhares de vértices.
        self.assertLess(len(a["poligonos"][0]["externo"]), 200)

    def test_imagem_sem_nodata_e_o_retangulo(self):
        a = rm.ler_area_geotiff(self.brit)
        self.assertEqual(a["nome"], "Britagem")
        self.assertEqual(len(a["poligonos"]), 1)
        self.assertLessEqual(len(a["poligonos"][0]["externo"]), 6)
        self.assertTrue(rm._na_area(a, _LAT0, _LON0 + 1200 / _KX))

    def test_imagem_sem_coordenadas_explica(self):
        import numpy as np, rasterio
        cam = self.tmp / "sem.tif"
        with rasterio.open(cam, "w", driver="GTiff", width=10, height=10,
                           count=1, dtype="uint8") as d:
            d.write(np.zeros((10, 10), "uint8"), 1)
        with self.assertRaises(RuntimeError) as ctx:
            rm.ler_area_geotiff(cam)
        self.assertIn("sistema de coordenadas", str(ctx.exception))

    def test_cada_imagem_e_uma_area(self):
        ar = rm.carregar_areas([self.cava, self.brit])
        self.assertEqual([a["nome"] for a in ar], ["Cava Norte", "Britagem"])
        self.assertTrue(all(a.get("imagem") for a in ar))

    def test_com_poligonos_a_imagem_vira_o_fundo_da_area(self):
        kmz = _gravar_areas(self.tmp, _caixa_kml("Pátio", 100, 500),
                            _caixa_kml("Longe", 50000, 50200))
        ar = rm.carregar_areas([kmz, self.cava])
        self.assertEqual([a["nome"] for a in ar], ["Pátio", "Longe"])
        self.assertTrue(ar[0]["imagem"].endswith("Cava Norte.tif"))
        self.assertIsNone(ar[1]["imagem"])

    def test_config_aceita_varios_arquivos(self):
        cfg = rm.configparser.ConfigParser()
        cfg.read_string(f"[survey]\nareas = {self.cava} ; {self.brit}\n")
        self.assertEqual(len(rm.carregar_areas(None, cfg)), 2)

    def test_segunda_leitura_vem_do_cache(self):
        from unittest import mock as _m
        rm.ler_area_geotiff(self.cava)
        ar = rm.ler_area_geotiff(self.cava)
        with _m.patch("rasterio.open", side_effect=AssertionError("releu")):
            a = rm.ler_area_geotiff(self.cava)
        self.assertEqual(a["poligonos"], ar["poligonos"])
        a2 = rm.carregar_areas([self.cava])[0]
        rm.fundo_da_area(a2)
        with _m.patch("rasterio.open", side_effect=AssertionError("releu")):
            f = rm.fundo_da_area(a2)
        self.assertEqual(f["arquivo"], "Cava Norte.tif")

    def test_imagem_grande_e_lida_reduzida(self):
        a = rm.carregar_areas([self.cava])[0]
        f = rm.fundo_da_area(a, max_px=400)
        self.assertLessEqual(max(f["rgb"].shape[:2]), 400)
        self.assertEqual(f["rgb"].shape[2], 3)
        self.assertEqual(f["crs"].to_epsg(), 31983)

    # ── o mapa ──
    def test_mapa_pinta_onde_mediu_e_respeita_o_contorno(self):
        import numpy as np
        ar = rm.carregar_areas([self.cava])
        sv, am, pr = rm.ler_meshmapper(self._captura())
        rm.cobertura_disponivel(am, pr)
        am, pr, _ = rm.separar_por_area(am, pr, ar)
        f = rm.fundo_da_area(ar[0])
        mapa = rm.mapa_sobre_imagem(ar[0], am, "sinal_cob", f)
        self.assertEqual(mapa.shape[:2], f["rgb"].shape[:2])
        from rasterio.warp import transform as wt
        inv = ~f["transform"]
        def px(x_m, dlat=0.0):
            xs, ys = wt("EPSG:4326", f["crs"], [_LON0 + x_m / _KX], [_LAT0 + dlat])
            c, l = inv * (xs[0], ys[0])
            return mapa[int(l), int(c)]
        # Na estrada, a 100 m: RSSI -63 a -65, verde da régua sobre o fundo.
        p = px(100)
        self.assertEqual(p[3], 255)
        self.assertGreater(int(p[1]), int(p[0]) + 30)
        # Longe da estrada (mais que o raio do calor), só a imagem.
        self.assertEqual(tuple(px(100, 0.00045)[:3]), (120, 110, 90))
        # Fora da elipse (canto): transparente.
        self.assertEqual(mapa[0, 0, 3], 0)

    def test_ppt_leva_o_mapa_no_lugar_da_moldura(self):
        import sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        from pptx import Presentation
        feitos = sm.gerar([self._captura()], str(self.tmp / "saida"),
                          aviso=lambda t: None, areas=[self.cava, self.brit])
        p = Presentation([f for f in feitos if f.suffix == ".pptx"][0])
        pags = [sl for sl in p.slides
                if rm._titulo_do_slide(sl).startswith(("Cava Norte · ", "Britagem · "))]
        self.assertTrue(pags)
        for sl in pags:
            textos = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
            self.assertNotIn("COLAR AQUI", textos)
            self.assertIn("Imagem: ", textos)
            self.assertTrue([sh for sh in sl.shapes if sh.shape_type == 13],
                            "página sem a figura do mapa")

    def test_mapas_saem_em_geotiff_no_sistema_da_imagem(self):
        import sys as _s, rasterio
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        feitos = sm.gerar([self._captura()], str(self.tmp / "saida"),
                          aviso=lambda t: None, areas=[self.cava, self.brit])
        tifs = sorted(f.name for f in feitos if f.suffix == ".tif")
        self.assertIn("Cava-Norte_sinal_cob_58GHz.tif", tifs)
        self.assertIn("Britagem_snr_58GHz.tif", tifs)
        with rasterio.open(self.tmp / "saida" / "mapas" / "Cava-Norte_sinal_cob_58GHz.tif") as d:
            self.assertEqual(d.crs.to_epsg(), 31983)
            self.assertEqual(d.count, 4)
            self.assertEqual(d.colorinterp[3].name, "alpha")
        with rasterio.open(self.tmp / "saida" / "mapas" / "Britagem_snr_58GHz.tif") as d:
            self.assertEqual(d.crs.to_epsg(), 4326)

    def test_sem_mapas_geotiff_o_ppt_ainda_leva_o_mapa(self):
        import sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        feitos = sm.gerar([self._captura()], str(self.tmp / "saida"),
                          aviso=lambda t: None, areas=[self.cava],
                          fazer_mapas=False)
        self.assertFalse([f for f in feitos if f.suffix == ".tif"])
        self.assertFalse((self.tmp / "saida" / "mapas").exists())
        from pptx import Presentation
        p = Presentation([f for f in feitos if f.suffix == ".pptx"][0])
        self.assertTrue([sl for sl in p.slides for sh in sl.shapes
                         if sh.has_text_frame and sh.text_frame.text.startswith("Imagem: ")])

    def test_area_de_poligono_sem_imagem_fica_com_a_moldura(self):
        import sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        kmz = _gravar_areas(self.tmp, _caixa_kml("Britagem", 900, 1600))
        feitos = sm.gerar([self._captura()], str(self.tmp / "saida"),
                          aviso=lambda t: None, areas=[kmz])
        from pptx import Presentation
        p = Presentation([f for f in feitos if f.suffix == ".pptx"][0])
        textos = " ".join(sh.text_frame.text for sl in p.slides for sh in sl.shapes
                          if sh.has_text_frame)
        self.assertIn("COLAR AQUI", textos)

    def test_verificacao_do_exe_confere_as_coordenadas(self):
        fonte = (Path(__file__).resolve().parent / "site_survey.py").read_text(
            encoding="utf-8")
        self.assertIn('warp.transform("EPSG:31983", "EPSG:4326"', fonte)
        spec = (Path(__file__).resolve().parent / "build" / "site_survey.spec"
                ).read_text(encoding="utf-8")
        self.assertIn('collect_data_files("rasterio")', spec)

    def test_janela_le_as_areas_fora_da_thread_da_tela(self):
        # GeoTIFF de drone tem gigabytes: lido na thread da janela, ela
        # congelava até terminar.
        fonte = (Path(__file__).resolve().parent / "site_survey.py").read_text(
            encoding="utf-8")
        i = fonte.index("def _ler_areas(arqs):")
        trecho = fonte[i:fonte.index("def adicionar_areas", i)]
        self.assertIn("threading.Thread", trecho)
        self.assertIn("rm.carregar_areas(arqs)", trecho)



# ══════════════════════════════════════════════════════════════════
# TESTES ATIVOS: latência e perda (ping) e throughput (iperf3 do rádio)
# ══════════════════════════════════════════════════════════════════
class TestPing(unittest.TestCase):
    """Latência e perda medidas pelo computador da coleta."""

    def test_rtt_mediano_e_perda_da_janela(self):
        respostas = iter([10.0, None, 30.0, 20.0, None, 40.0] * 50)
        p = rm.Pinger(["a"], pingar=lambda ip, t: next(respostas))
        import time as _t
        agora = _t.time()
        for k, r in enumerate([10.0, None, 30.0, 20.0, None]):
            p.hist["a"].append((agora - 8 + k, r))
        rtt, perda = p.rtt_e_perda("a", agora)
        self.assertEqual(rtt, 20.0)               # mediana de 10, 20, 30
        self.assertEqual(perda, 40.0)             # 2 de 5 sem resposta

    def test_pouco_ping_nao_e_medicao(self):
        import time as _t
        p = rm.Pinger(["a"])
        p.hist["a"].append((_t.time(), 5.0))
        self.assertEqual(p.rtt_e_perda("a"), (None, None))

    def test_sem_resposta_e_perda_total_e_latencia_vazia(self):
        import time as _t
        p = rm.Pinger(["a"])
        for k in range(4):
            p.hist["a"].append((_t.time() - k, None))
        self.assertEqual(p.rtt_e_perda("a"), (None, 100.0))

    def test_ping_do_radio_em_teste_nao_conta(self):
        import time as _t
        p = rm.Pinger(["a"])
        agora = _t.time()
        for k in range(10):
            p.hist["a"].append((agora - 9 + k, 900.0 if k >= 5 else 10.0))
        p.excluir("a", agora - 4.5)              # throughput começou
        self.assertEqual(p.rtt_e_perda("a", agora), (10.0, 0.0))
        self.assertEqual(p.mediana_recente(), 10.0)
        p.excluir("a", agora - 4.5, agora - 0.5)  # terminou
        self.assertEqual(p.rtt_e_perda("a", agora + 0.4), (10.0, 0.0))

    def test_pinger_de_verdade_com_pingar_falso(self):
        import time as _t
        p = rm.Pinger(["a", "b"], intervalo_s=0.1, timeout_s=0.1,
                      pingar=lambda ip, t: 7.0 if ip == "a" else None).iniciar()
        _t.sleep(0.8); p.parar()
        self.assertEqual(p.rtt_e_perda("a")[0], 7.0)
        self.assertEqual(p.rtt_e_perda("b"), (None, 100.0))
        self.assertEqual(p.mediana_recente(), 7.0)
        self.assertGreater(p.enviados, 6)

    def test_windows_usa_a_api_do_sistema_sem_administrador(self):
        fonte = inspect.getsource(rm._ping_windows)
        self.assertIn("IcmpSendEcho", fonte)
        self.assertNotIn("SOCK_RAW", fonte)


class TestIperfDaSaida(unittest.TestCase):
    """O resultado do iperf3, do jeito que ele escreve."""

    def test_tcp_texto_vale_o_lado_que_recebeu(self):
        r = rm.iperf_de_texto(SAIDA_IPERF_TCP)
        self.assertEqual((r["mbps"], r["mbps_enviado"], r["mbps_recebido"]),
                         (20.5, 21.0, 20.5))
        self.assertEqual(r["retransmissoes"], 3)
        self.assertEqual(r["segundos"], 5.03)

    def test_udp_texto_traz_jitter_e_perda(self):
        r = rm.iperf_de_texto(
            "[  5]   0.00-5.00   sec  1.25 MBytes  2.10 Mbits/sec  0.000 ms  0/905 (0%)  sender\n"
            "[  5]   0.00-5.04   sec  1.24 MBytes  2.07 Mbits/sec  0.045 ms  3/905 (0.33%)  receiver\n")
        self.assertEqual(r["mbps"], 2.07)
        self.assertEqual((r["jitter_ms"], r["perda_pct"]), (0.045, 0.33))

    def test_varias_conexoes_usa_a_soma(self):
        r = rm.iperf_de_texto(
            "[  5]   0.00-5.00   sec  6.0 MBytes  10.1 Mbits/sec    0   sender\n"
            "[  7]   0.00-5.00   sec  6.0 MBytes  10.2 Mbits/sec    0   sender\n"
            "[SUM]   0.00-5.00   sec  12.0 MBytes  20.3 Mbits/sec    1   sender\n"
            "[  5]   0.00-5.02   sec  5.9 MBytes  9.9 Mbits/sec        receiver\n"
            "[  7]   0.00-5.02   sec  5.9 MBytes  10.0 Mbits/sec       receiver\n"
            "[SUM]   0.00-5.02   sec  11.8 MBytes  19.9 Mbits/sec      receiver\n")
        self.assertEqual(r["mbps"], 19.9)

    def test_unidades(self):
        r = rm.iperf_de_texto("[  5]   0.00-5.00   sec  640 KBytes  850 Kbits/sec   receiver")
        self.assertEqual(r["mbps"], 0.85)
        r = rm.iperf_de_texto("[  5]   0.00-5.00   sec  1.2 GBytes  1.05 Gbits/sec   receiver")
        self.assertEqual(r["mbps"], 1050.0)

    def test_json(self):
        import json as _j
        tcp = {"end": {"sum_sent": {"bits_per_second": 21e6, "retransmits": 2, "seconds": 5},
                       "sum_received": {"bits_per_second": 20.5e6}}}
        r = rm.iperf_de_texto(_j.dumps(tcp))
        self.assertEqual((r["mbps"], r["retransmissoes"]), (20.5, 2))
        udp = {"end": {"sum": {"bits_per_second": 2.07e6, "jitter_ms": 0.04,
                               "lost_percent": 0.3, "seconds": 5}}}
        r = rm.iperf_de_texto(_j.dumps(udp))
        self.assertEqual((r["mbps"], r["perda_pct"]), (2.07, 0.3))

    def test_erro_do_iperf_vira_motivo_e_nunca_zero(self):
        r = rm.iperf_de_texto("iperf3: error - unable to connect to server: Connection refused")
        self.assertEqual(r, {"erro": "unable to connect to server: Connection refused"})
        self.assertIsNone(rm.iperf_de_texto("qualquer outra coisa"))


@unittest.skipUnless(_tem_bcapi(), "rajant-api/protobuf ausentes")
class TestIperfNoRadio(_ComBCAPIReal, unittest.TestCase):
    """A tarefa IPERF3, contra o rádio falso que fala o protocolo real."""

    def test_pede_so_iperf3_com_os_parametros(self):
        radio = _RadioBCAPI()
        r = rm.bc_iperf3(_bc_de_teste(radio), "10.188.96.30", segundos=1,
                         reverso=True, limite_mbps=50)
        self.assertEqual(r["mbps"], 20.5)
        pedidos = [m.runTask for m in radio.pedidos if m.HasField("runTask")]
        self.assertEqual(len(pedidos), 1)
        t = pedidos[0]
        self.assertEqual(t.action, t.IPERF3)
        self.assertEqual((t.iperf3.server, t.iperf3.time, t.iperf3.reverse,
                          t.iperf3.bitrate, t.iperf3.testMode),
                         ("10.188.96.30", 1, True, 50000000, t.iperf3.TCP))
        self.assertIn("receiver", r["texto"])

    def test_recusa_e_ocupado(self):
        with self.assertRaises(rm.IperfRecusado):
            rm.bc_iperf3(_bc_de_teste(_RadioBCAPI(recusa_iperf="permission denied")),
                         "10.0.0.1", segundos=1)
        with self.assertRaises(rm.IperfOcupado):
            rm.bc_iperf3(_bc_de_teste(_RadioBCAPI(
                recusa_iperf="Cannot run new task IPERF3: task TRACE is already running")),
                "10.0.0.1", segundos=1)

    def test_saida_de_outra_tarefa_e_ocupado(self):
        with self.assertRaises(rm.IperfOcupado):
            rm.bc_iperf3(_bc_de_teste(_RadioBCAPI(id_saida=99)), "10.0.0.1",
                         segundos=1)

    @staticmethod
    def _iperf3result(udp=False):
        """Um Iperf3Result como o do CA-1017 (09/11/2026): binário, com os
        dois IPs no começo — e não o texto do iperf3."""
        from rajant_api import Common_pb2
        r = Common_pb2.Iperf3Result()
        r.sender, r.receiver = "10.188.99.17", "10.188.96.140"
        r.latency, r.bcUtilization = 12.5, 25
        r.sendresults.bps = 48.3e6
        r.receiveresults.bps = 47.9e6
        if udp:
            r.receiveresults.jitter, r.receiveresults.packetLossPercent = 1.2, 0.5
        else:
            r.sendresults.retransmits = 7
        return r.SerializeToString()

    def test_resultado_em_protobuf_como_o_radio_devolve(self):
        reg = []
        r = rm.bc_iperf3(_bc_de_teste(_RadioBCAPI(saida_iperf=self._iperf3result())),
                         "10.188.96.140", segundos=1, registro=reg)
        self.assertEqual((r["mbps"], r["mbps_enviado"], r["mbps_recebido"]), (47.9, 48.3, 47.9))
        self.assertEqual(r["retransmissoes"], 7)
        # TCP não mede jitter nem perda: None, e não 0.
        self.assertEqual((r["jitter_ms"], r["perda_pct"]), (None, None))
        self.assertEqual((r["origem"], r["destino"], r["segundos"]),
                         ("10.188.99.17", "10.188.96.140", 1))
        self.assertIn('sender: "10.188.99.17"', r["texto"])
        self.assertIn("saída (Iperf3Result)", [rot for rot, _ in reg])

    def test_resultado_em_protobuf_udp_traz_jitter_e_perda(self):
        r = rm.bc_iperf3(_bc_de_teste(_RadioBCAPI(saida_iperf=self._iperf3result(udp=True))),
                         "10.188.96.140", segundos=1, modo="UDP")
        self.assertEqual((r["jitter_ms"], r["perda_pct"], r["retransmissoes"]), (1.2, 0.5, None))

    def test_texto_do_iperf3_nao_passa_por_protobuf(self):
        self.assertIsNone(rm.iperf_de_proto(SAIDA_IPERF_TCP.encode()))
        self.assertIsNone(rm.iperf_de_proto(b""))

    def test_resultado_marcado_como_texto_ainda_e_lido(self):
        # 13/11/2026, ERM-30 PTP: o resultado era protobuf e saía como "sem
        # resultado". O `content` que o rádio declara não decide nada.
        r = rm.bc_iperf3(_bc_de_teste(_RadioBCAPI(saida_iperf=self._iperf3result(),
                                                  formato="marcado_texto")),
                         "10.188.96.140", segundos=1)
        self.assertEqual(r["mbps"], 47.9)

    def test_bytes_como_vieram_do_campo(self):
        # Os 68 bytes do ERM-30 PTP reconstruídos do log (os bytes acima de
        # 127 perderam o valor; os demais são exatos), com um campo 8 que
        # a rajant-api 0.1.1 não conhece. Tem de ser lido mesmo assim.
        X = 0x80
        b = bytearray(b"\x0a\x0d10.188.97.139\x12\x0d10.188.96.140")
        b += b"\x1d" + bytes([X, 0x70, 0x2b, 0x41]) + b"\x20\x00"
        env = b"\x09" + bytes([X, 0x5a, 0x04, 0x58, X, 0x18, 0x74, 0x41]) + b"\x10" + bytes([X, 0x06]) + b"\x28\x00"
        b += b"\x2a" + bytes([len(env)]) + env
        rec = b"\x09" + bytes([0x7a, 0x5f, X, X, X, 0x19, 0x72, 0x41]) + b"\x28\x01"
        b += b"\x32" + bytes([len(rec)]) + rec + b"\x40" + bytes([X, X, 0x08])
        t = rm.iperf_de_proto(bytes(b), 10, "TCP")
        self.assertEqual((t["mbps_enviado"], t["mbps_recebido"], t["mbps"]), (21.07, 18.98, 18.98))
        self.assertEqual((t["origem"], t["destino"], t["latencia"]),
                         ("10.188.97.139", "10.188.96.140", 10.71))
        self.assertEqual(t["retransmissoes"], 768)

    def test_sem_resultado_mostra_os_bytes_em_hexadecimal(self):
        with self.assertRaises(rm.IperfIndisponivel) as ctx:
            rm.bc_iperf3(_bc_de_teste(_RadioBCAPI(saida_iperf="nada de útil aqui")),
                         "10.0.0.1", segundos=1)
        self.assertRegex(str(ctx.exception), r"hex: (?:[0-9a-f]{2} )+")
        self.assertIn("bytes", str(ctx.exception))

    def test_espera_pelo_resultado_cresce_com_o_teste(self):
        # 5 s de teste → 40 s de espera; 10 s → 50 s. Os 15 s de antes não
        # bastaram para um teste de 10 s (TT-3503, 13/11/2026).
        self.assertEqual(rm.espera_resultado_iperf_s(5), 40.0)
        self.assertEqual(rm.espera_resultado_iperf_s(10), 50.0)
        self.assertGreater(rm.espera_resultado_iperf_s(10), 15.0)

    def test_saida_sem_resultado_explica(self):
        with self.assertRaises(rm.IperfIndisponivel) as ctx:
            rm.bc_iperf3(_bc_de_teste(_RadioBCAPI(
                saida_iperf="iperf3: error - unable to connect to server")),
                "10.0.0.1", segundos=1)
        self.assertIn("unable to connect", str(ctx.exception))

    def test_so_trace_e_iperf3_saem_para_o_radio(self):
        # A mesma mensagem pede REBOOT, ZEROIZE, CLEAR, KICK, INSTALL…
        import re as _re
        fonte = (Path(__file__).resolve().parent / "motor_survey.py").read_text(
            encoding="utf-8")
        acoes = set(_re.findall(r"type\(m\.runTask\)\.(\w+)", fonte))
        self.assertEqual(acoes, {"TRACE", "IPERF3"})
        self.assertEqual(len(_re.findall(r"runTask\.action\s*=", fonte)), 2)
        self.assertEqual(rm.TAREFAS_PERMITIDAS, ("TRACE", "IPERF3"))
        for f in ("coleta_rajant.py", "site_survey.py", "survey_meshmapper.py"):
            src = (Path(__file__).resolve().parent / f).read_text(encoding="utf-8")
            self.assertNotIn("runTask", src, f)


@unittest.skipUnless(_tem_bcapi(), "rajant-api/protobuf ausentes")
class TestTestesAtivosNaColeta(_ComBCAPIReal, unittest.TestCase):
    """Ping e throughput durante a coleta, contra rádios falsos."""

    def setUp(self):
        super().setUp()
        import coleta_rajant as col
        from rajant_api import Breadcrumb
        self.col = col
        self._orig = rm.Breadcrumb
        radios = self.radios = {}

        class BCFalso(Breadcrumb):
            def reachable(s): return True
            def setup_connection_socket(s):
                s.connection = radios[s.host].conectar(login=True)
        rm.Breadcrumb = BCFalso

    def tearDown(self):
        rm.Breadcrumb = self._orig
        super().tearDown()

    def _rodar(self, frota, segundos=2.0, pingar=None, **kw):
        import time as _t, threading as _th
        from unittest import mock as _m
        for ip, (_n, r) in frota.items():
            self.radios[ip] = r
        avisos = []
        with _m.patch.object(rm, "ping_icmp", pingar or (lambda ip, t=1.0: None)):
            c = self.col.Coleta({ip: n for ip, (n, _r) in frota.items()},
                                passo_m=1.0, aviso=avisos.append,
                                ping_intervalo_s=0.1, **kw)
            th = _th.Thread(target=c.rodar, args=(0,), daemon=True)
            th.start(); _t.sleep(segundos); c.parar(); th.join(30)
        return c, avisos

    def test_amostra_leva_latencia_e_perda_do_ping(self):
        c, _ = self._rodar({"10.0.0.6": ("CA-1006", _RadioBCAPI())}, 2.5,
                           pingar=lambda ip, t=1.0: 12.0)
        com = [a for a in c.amostras if a.get("rtt") is not None]
        self.assertTrue(com, "nenhuma amostra com latência")
        self.assertEqual({a["rtt"] for a in com}, {12.0})
        self.assertEqual({a["perda"] for a in com}, {0.0})

    def test_radio_que_nunca_responde_ping_fica_sem_medicao(self):
        c, avisos = self._rodar({"10.0.0.6": ("CA-1006", _RadioBCAPI())}, 2.0)
        self.assertTrue(c.amostras)
        self.assertTrue(all(a.get("rtt") is None and a.get("perda") is None
                            for a in c.amostras))
        self.assertTrue([l for l in avisos if "não responderam a nenhum ping" in l])

    def test_throughput_roda_e_a_amostra_nao_perde_o_trace(self):
        c, avisos = self._rodar({"10.0.0.6": ("CA-1006", _RadioBCAPI())}, 5.0,
                                pingar=lambda ip, t=1.0: 8.0,
                                iperf_servidor="10.188.96.30", iperf_segundos=1)
        self.assertTrue(c.testes, avisos)
        t = c.testes[0]
        self.assertEqual((t["mbps"], t["sentido"], t["servidor_iperf"]),
                         (20.5, "envio", "10.188.96.30"))
        self.assertIsNotNone(t["lat"])
        self.assertEqual(c.trace_ocupado, 0)
        pedidos = [m.runTask for m in self.radios["10.0.0.6"].pedidos
                   if m.HasField("runTask") and m.runTask.action == m.runTask.IPERF3]
        self.assertEqual(len(pedidos), 1)    # um por rádio no intervalo

    def test_rede_carregada_pausa_o_throughput(self):
        c, avisos = self._rodar({"10.0.0.6": ("CA-1006", _RadioBCAPI())}, 3.5,
                                pingar=lambda ip, t=1.0: 450.0,
                                iperf_servidor="10.188.96.30", iperf_segundos=1)
        self.assertFalse(c.testes)
        self.assertTrue([l for l in avisos if "throughput em pausa" in l])

    def _frota_paralela(self, lat_b, mesma_erm=False):
        # Duas ERMs diferentes (encap → serial na malha) e, com
        # `mesma_erm`, as duas saindo pela mesma.
        frota = {"10.0.0.6": ("CA-1006", _RadioBCAPI(encap=128433)),
                 "10.0.0.7": ("CA-1007", _RadioBCAPI(
                     encap=128433 if mesma_erm else 128434, lat_nmea=lat_b))}
        malha = {"10.188.97.80": {"nome": "ERM-08", "serial": 128433},
                 "10.188.97.90": {"nome": "ERM-09", "serial": 128434}}
        return frota, malha

    def test_longe_um_do_outro_testam_ao_mesmo_tempo(self):
        # 0,54' de latitude ≈ 1 km.
        frota, malha = self._frota_paralela("1854.1843S")
        c, avisos = self._rodar(frota, 6.0, pingar=lambda ip, t=1.0: 8.0,
                                iperf_servidor="10.188.96.30", iperf_segundos=3,
                                iperf_intervalo_s=2, malha=malha)
        self.assertEqual({t["radio"] for t in c.testes}, {"CA-1006", "CA-1007"}, avisos)
        self.assertEqual(c.iperf_max_simultaneos, 2)
        a, b = sorted(t["ts"] for t in c.testes)
        self.assertLess(b - a, 3.0)                     # o segundo começou antes do fim do primeiro

    def test_perto_um_do_outro_nao_testam_juntos(self):
        # 0,0557' ≈ 100 m, abaixo dos 300 m.
        frota, malha = self._frota_paralela("1853.7000S")
        c, _ = self._rodar(frota, 6.0, pingar=lambda ip, t=1.0: 8.0,
                           iperf_servidor="10.188.96.30", iperf_segundos=3,
                           iperf_intervalo_s=2, malha=malha)
        self.assertTrue(c.testes)
        self.assertEqual(c.iperf_max_simultaneos, 1)

    def test_mesma_erm_nao_testa_junto_mesmo_longe(self):
        frota, malha = self._frota_paralela("1854.1843S", mesma_erm=True)
        c, _ = self._rodar(frota, 6.0, pingar=lambda ip, t=1.0: 8.0,
                           iperf_servidor="10.188.96.30", iperf_segundos=3,
                           iperf_intervalo_s=2, malha=malha)
        self.assertTrue(c.testes)
        self.assertEqual(c.iperf_max_simultaneos, 1)

    def test_leituras_seguem_durante_o_teste(self):
        # O teste roda na thread dele: o rádio em teste continua sendo lido.
        c, _ = self._rodar({"10.0.0.6": ("CA-1006", _RadioBCAPI())}, 5.0,
                           pingar=lambda ip, t=1.0: 8.0,
                           iperf_servidor="10.188.96.30", iperf_segundos=3)
        t0 = c.testes[0]["ts"]
        durante = [a for a in c.amostras if t0 + 0.5 < a["ts"] < t0 + 2.5]
        self.assertTrue(durante, "nenhuma leitura enquanto o iperf3 rodava")

    def test_recusa_tira_o_radio_e_varios_desligam(self):
        frota = {f"10.0.0.{k}": (f"CA-10{k:02d}", _RadioBCAPI(
            recusa_iperf="permission denied")) for k in range(6, 11)}
        c, avisos = self._rodar(frota, 4.0, iperf_servidor="10.188.96.30",
                                iperf_segundos=1, iperf_intervalo_s=10)
        self.assertTrue(c.iperf_sem)
        self.assertTrue(c.amostras, "a recusa do iperf parou a coleta")

    def test_agenda_escolhe_quem_esta_ha_mais_tempo_sem_teste(self):
        import time as _t
        c = self.col.Coleta({"a": "A", "b": "B", "srv": "ERB-01"}, aviso=lambda t: None,
                            iperf_servidor="srv")
        agora = _t.time()
        for k, ip in enumerate(("a", "b", "srv")):
            c.ultima_amostra[ip] = {"ts": agora, "servidor": f"ERM-{k}",
                                    "lat": -18.9 - k * 0.01, "lon": -43.4}
        c.iperf_ultimo["a"] = _t.monotonic() - 5000
        self.assertEqual(c._proximo_teste(), "b")       # nunca testado
        self.assertIn("b", c.em_teste)                  # já reservado
        self.assertEqual(c._proximo_teste(), "a")
        c.em_teste.clear()
        self.assertIsNone(c._proximo_teste())           # todos recentes
        # o próprio servidor nunca é testado contra si mesmo


class TestThroughputNosRelatorios(unittest.TestCase):
    """Os testes de throughput no banco, no KMZ, no PPT e no Excel."""

    def setUp(self):
        import tempfile, os, shutil, types, json as _j
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        antes = os.getcwd(); os.chdir(self.tmp)
        self.addCleanup(os.chdir, antes)
        cap = self.tmp / "captura.json"
        cap.write_text(_j.dumps(_captura_sintetica()), encoding="utf-8")
        sv, am, pr = rm.ler_meshmapper(str(cap))
        for k, a in enumerate(am):
            a["rtt"] = 15.0 + k % 5
            a["perda"] = 0.0
        lon = lambda x: _LON0 + x / _KX
        testes = [{"radio": "CA-1006", "ip": "10.0.0.6", "ts": am[10]["ts"],
                   "lat": _LAT0, "lon": lon(x), "banda": "5.8 GHz", "saida": "ERM-08",
                   "servidor_iperf": "10.188.96.30", "sentido": sen, "modo": "TCP",
                   "segundos": 5, "mbps": v}
                  for x, sen, v in ((150, "envio", 21.0), (400, "recebimento", 35.5),
                                    (1000, "envio", 4.2), (1950, "envio", 9.0))]
        self.c = types.SimpleNamespace(amostras=am, peers=pr, nome="t",
                                       inicio=am[0]["ts"], fim=am[-1]["ts"],
                                       trace_destino=None, trace_ok=0,
                                       testes=testes)

    def _gerar(self, areas=None):
        import sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import coleta_rajant as col
        return col.gravar_e_gerar(self.c, str(self.tmp / "saida"),
                                  aviso=lambda t: None, areas=areas or [])

    def test_sem_areas_tudo_entra(self):
        import zipfile
        from pptx import Presentation
        from openpyxl import load_workbook
        feitos = self._gerar()
        doc = zipfile.ZipFile([f for f in feitos if f.suffix == ".kmz"][0]).read(
            "doc.kml").decode()
        self.assertIn("<name>Throughput (iperf3) (4)</name>", doc)
        self.assertIn("<name>35.5 Mbps</name>", doc)
        p = Presentation([f for f in feitos if f.suffix == ".pptx"][0])
        tits = [rm._titulo_do_slide(s) for s in p.slides]
        self.assertIn("Throughput (iperf3)", tits)
        texto = " ".join(
            [sh.text_frame.text for s in p.slides for sh in s.shapes if sh.has_text_frame]
            + [c.text for s in p.slides for sh in s.shapes
               if getattr(sh, "has_table", False) and sh.has_table
               for lin in sh.table.rows for c in lin.cells])
        self.assertIn("iperf3 do próprio rádio até 10.188.96.30", texto)
        self.assertIn("ping do computador da coleta", texto)
        self.assertNotIn("Grandezas não medidas", texto)
        # Latência e perda medidas viram página como as outras grandezas.
        self.assertTrue([t for t in tits if t.startswith("Latência (RTT)")])
        wb = load_workbook([f for f in feitos if f.suffix == ".xlsx"][0])
        self.assertIn("Throughput", wb.sheetnames)
        self.assertIn("Latência (ms)", [c.value for c in wb["Amostras"][4]])

    def test_com_areas_o_teste_de_fora_sai_e_cada_area_tem_a_sua_pagina(self):
        import sqlite3
        kmz = _gravar_areas(self.tmp, *[_caixa_kml(n, a, b, h)
                                        for n, a, b, h in _AREAS_PADRAO])
        feitos = self._gerar(areas=[kmz])
        from pptx import Presentation
        p = Presentation([f for f in feitos if f.suffix == ".pptx"][0])
        tits = [rm._titulo_do_slide(s) for s in p.slides]
        self.assertIn("Cava Norte · Throughput (iperf3)", tits)
        self.assertIn("Britagem · Throughput (iperf3)", tits)
        con = sqlite3.connect(self.tmp / "surveys.db")
        n = con.execute("SELECT COUNT(*), COUNT(DISTINCT area) FROM teste_vazao "
                        "WHERE survey_id=(SELECT MAX(id) FROM survey)").fetchone()
        con.close()
        self.assertEqual(n, (3, 2))          # o de 1950 m está fora das áreas

    def test_com_imagem_o_throughput_vai_no_mapa_da_area(self):
        try:
            import rasterio  # noqa: F401
        except ImportError:
            self.skipTest("rasterio ausente")
        cava = _tif_utm(self.tmp / "Cava Norte.tif", -20, 700)
        feitos = self._gerar(areas=[cava])
        from pptx import Presentation
        p = Presentation([f for f in feitos if f.suffix == ".pptx"][0])
        pag = [s for s in p.slides
               if rm._titulo_do_slide(s) == "Cava Norte · Throughput (iperf3)"][0]
        self.assertTrue([sh for sh in pag.shapes if sh.shape_type == 13])
        textos = " ".join(sh.text_frame.text for sh in pag.shapes if sh.has_text_frame)
        self.assertIn("azul: subida", textos)


class TestTestesAtivosNaJanela(unittest.TestCase):
    def setUp(self):
        self.fonte = (Path(__file__).resolve().parent / "site_survey.py").read_text(
            encoding="utf-8")

    def test_throughput_nasce_desligado_e_ping_ligado(self):
        self.assertIn("v_vaz = tk.BooleanVar(value=False)", self.fonte)
        self.assertIn("v_ping = tk.BooleanVar(value=True)", self.fonte)

    def test_ha_o_diagnostico_de_campo_do_iperf(self):
        self.assertIn('text="Testar iperf"', self.fonte)
        self.assertIn("col.testar_iperf(", self.fonte)



# ══════════════════════════════════════════════════════════════════
# COBERTURA ESTIMADA PELO RELEVO (LAS)
# ══════════════════════════════════════════════════════════════════
def _las_sintetico(caminho, x0_m, x1_m, crista=(480, 520, 40.0), passo=1.0,
                   com_crs=True, ruido_alto=False, cristas=None):
    """LAS de terreno plano a 900 m com uma crista no meio (de crista[0] a
    crista[1] metros a leste da origem, crista[2] m de altura), em SIRGAS
    2000 / UTM 23S. `ruido_alto`: um ponto de classe 7 (ruído) a 2000 m."""
    import numpy as np, laspy
    from rasterio.warp import transform as wt
    from rasterio.crs import CRS
    lons = [_LON0 + x0_m / _KX, _LON0 + x1_m / _KX]
    lats = [_LAT0 - 0.0006, _LAT0 + 0.0006]
    xs, ys = wt("EPSG:4326", "EPSG:31983", lons, lats)
    gx, gy = np.meshgrid(np.arange(min(xs), max(xs), passo),
                         np.arange(min(ys), max(ys), passo))
    gx, gy = gx.ravel(), gy.ravel()
    ox, _ = wt("EPSG:4326", "EPSG:31983", [_LON0], [_LAT0])
    e = gx - ox[0]
    z = np.full(gx.shape, 900.0)
    for c in (cristas if cristas is not None else ([crista] if crista else [])):
        z = np.where((e >= c[0]) & (e <= c[1]), 900.0 + c[2], z)
    cl = np.full(gx.shape, 2, dtype=np.uint8)
    if ruido_alto:
        z[len(z) // 2] = 2000.0; cl[len(z) // 2] = 7
    h = laspy.LasHeader(point_format=3, version="1.4")
    h.offsets = [gx.min(), gy.min(), 0]; h.scales = [0.01, 0.01, 0.01]
    if com_crs:
        h.vlrs.append(laspy.vlrs.known.WktCoordinateSystemVlr(
            CRS.from_epsg(31983).to_wkt()))
    l = laspy.LasData(h); l.x, l.y, l.z = gx, gy, z
    l.classification = cl
    l.write(str(caminho))
    return str(caminho)


class TestCoberturaEstimada(unittest.TestCase):
    """Estimativa pelo relevo, calibrada com o survey, nos tif das áreas."""

    def setUp(self):
        try:
            import rasterio, laspy  # noqa: F401
        except ImportError:
            self.skipTest("rasterio/laspy ausentes")
        import tempfile, os, shutil, sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import cobertura_estimada as ce
        self.ce = ce
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        antes = os.getcwd(); os.chdir(self.tmp)
        self.addCleanup(os.chdir, antes)
        self.las = _las_sintetico(self.tmp / "Cava Norte.las", -50, 760)

    def _xy(self, mos, x_m, dlat=0.0):
        from rasterio.warp import transform as wt
        xs, ys = wt("EPSG:4326", mos["crs"], [_LON0 + x_m / _KX], [_LAT0 + dlat])
        return xs[0], ys[0]

    def _tx(self, x_m=100, **kw):
        return dict({"nome": "ERM-08 PTP CAM", "lat": _LAT0, "lon": _LON0 + x_m / _KX,
                     "altura_m": 9, "potencia": {"5.8 GHz": 24.0}}, **kw)

    # ── terreno ──
    def test_terreno_e_o_ponto_mais_alto_da_celula_sem_ruido(self):
        las = _las_sintetico(self.tmp / "r.las", -50, 760, ruido_alto=True)
        t = self.ce.ler_terreno_las(las)
        import numpy as np
        self.assertEqual(t["crs"].to_epsg(), 31983)
        self.assertAlmostEqual(float(np.nanmax(t["z"])), 940.0, delta=0.01)
        self.assertAlmostEqual(float(np.nanmin(t["z"])), 900.0, delta=0.01)

    def test_las_sem_crs_explica_e_aceita_o_do_config(self):
        las = _las_sintetico(self.tmp / "sem.las", 0, 200, crista=None, com_crs=False)
        with self.assertRaises(RuntimeError) as ctx:
            self.ce.ler_terreno_las(las)
        self.assertIn("crs_las", str(ctx.exception))
        t = self.ce.ler_terreno_las(las, crs="EPSG:31983")
        self.assertEqual(t["crs"].to_epsg(), 31983)

    def test_las_sem_crs_usa_o_da_imagem_da_mesma_area(self):
        las = _las_sintetico(self.tmp / "Britagem.las", 900, 1600, crista=None,
                             com_crs=False)
        tif = _tif_utm(self.tmp / "Britagem.tif", 900, 1600, px=1.0)
        ar = rm.carregar_areas([tif, las])
        self.assertEqual(len(ar), 1)
        self.assertTrue(ar[0]["terreno"].endswith("Britagem.las"))

    def test_las_e_tif_da_mesma_area_viram_uma_area(self):
        tif = _tif_utm(self.tmp / "Cava Norte.tif", -20, 700, px=1.0)
        ar = rm.carregar_areas([self.las, tif])
        self.assertEqual([a["nome"] for a in ar], ["Cava Norte"])
        self.assertTrue(ar[0]["imagem"].endswith("Cava Norte.tif"))
        self.assertTrue(ar[0]["terreno"].endswith("Cava Norte.las"))

    def test_so_o_las_tambem_e_area(self):
        ar = rm.carregar_areas([self.las])
        self.assertEqual(ar[0]["nome"], "Cava Norte")
        self.assertTrue(rm._na_area(ar[0], _LAT0, _LON0 + 300 / _KX))

    # ── o modelo ──
    def test_difracao_do_gume_de_faca(self):
        j = self.ce.perda_difracao_db([-1.0, 0.0, 1.0, 2.4])
        self.assertEqual(j[0], 0.0)
        self.assertAlmostEqual(j[1], 6.0, delta=0.1)      # ITU-R P.526: ~6 dB
        self.assertAlmostEqual(j[2], 13.9, delta=0.2)
        self.assertAlmostEqual(j[3], 20.5, delta=0.3)

    def test_sem_obstaculo_e_espaco_livre_e_atras_da_crista_cai(self):
        import math as _m
        mos = self.ce.mosaico([self.las])
        med = [("ERM-08 PTP CAM", "5.8 GHz", *self._xy(mos, x), -60.0)
               for x in (200, 470, 560)]
        g, pares, usados = self.ce.estimar(mos, [self._tx()], ["5.8 GHz"],
                                           self.ce.PADROES, med)
        v200, v470, v560 = (p[3] for p in pares)
        # 100 m a 5785 MHz: 87,7 dB de espaço livre; 24 + 6 + 5 − 1 = 34.
        livre = 34 - (20 * _m.log10(100) + 20 * _m.log10(5785) - 27.55)
        self.assertAlmostEqual(v200, livre, delta=0.5)
        self.assertGreater(v470, v560 + 20)                # a crista barra
        self.assertEqual(usados[0]["altura_usada"], 9)

    def test_altura_maior_passa_por_cima_da_crista(self):
        # Crista de 10 m a 380–420 m da ERM, veículo a 500 m: com 9 m de
        # mastro a linha passa ~5 m abaixo da crista; com 60 m, ~3 m acima.
        las = _las_sintetico(self.tmp / "baixa.las", -50, 760, crista=(480, 520, 10.0))
        mos = self.ce.mosaico([las])
        med = [("ERM-08 PTP CAM", "5.8 GHz", *self._xy(mos, 600), -60.0)]
        _, baixo, _ = self.ce.estimar(mos, [self._tx(altura_m=9)], ["5.8 GHz"],
                                      self.ce.PADROES, med)
        _, alto, _ = self.ce.estimar(mos, [self._tx(altura_m=60)], ["5.8 GHz"],
                                     self.ce.PADROES, med)
        self.assertGreater(alto[0][3], baixo[0][3] + 8)

    def test_duas_cristas_atenuam_mais_que_uma(self):
        # A 2ª bancada entre a 1ª e o veículo soma perda (Deygout): numa
        # cava o sinal costuma passar por mais de uma.
        uma = _las_sintetico(self.tmp / "uma.las", -50, 900, cristas=[(300, 320, 20.0)])
        duas = _las_sintetico(self.tmp / "duas.las", -50, 900,
                              cristas=[(300, 320, 20.0), (500, 520, 20.0)])
        res = []
        for las in (uma, duas):
            mos = self.ce.mosaico([las])
            med = [("ERM-08 PTP CAM", "5.8 GHz", *self._xy(mos, x), -60.0) for x in (450, 700)]
            _, pares, _ = self.ce.estimar(mos, [self._tx()], ["5.8 GHz"], self.ce.PADROES, med)
            res.append([p[3] for p in pares])
        self.assertAlmostEqual(res[0][0], res[1][0], delta=0.5)   # antes da 2ª, igual
        # Depois, bem mais perda. (Muros de 20 m de largura: o canto de trás
        # do 1º também é crista, ~13 dB; antes ele ficava de fora e
        # escondia o 2º muro — a diferença chegou a dar 0.)
        self.assertGreater(res[0][1] - res[1][1], 8)

    def test_setor_atenua_fora_da_abertura(self):
        mos = self.ce.mosaico([self.las])
        med = [("ERM-08 PTP CAM", "5.8 GHz", *self._xy(mos, x), -60.0) for x in (200, 0)]
        _, omni, _ = self.ce.estimar(mos, [self._tx()], ["5.8 GHz"], self.ce.PADROES, med)
        # Setor apontado para o leste (90°), 60° de abertura: o ponto a
        # oeste (x = 0) fica atrás da antena.
        _, setor, _ = self.ce.estimar(mos, [self._tx(azimute=90, abertura=60)],
                                      ["5.8 GHz"], self.ce.PADROES, med)
        self.assertAlmostEqual(setor[0][3], omni[0][3], delta=0.5)
        self.assertAlmostEqual(omni[1][3] - setor[1][3], 20.0, delta=0.5)

    def test_abertura_vertical_atenua_quem_esta_muito_abaixo(self):
        # Mastro de 60 m em terreno plano. A 50 m o veículo está ~48° abaixo
        # da antena, fora do feixe de 15°: 20 dB a menos. A 600 m, ~5,3°
        # abaixo, dentro dele: 12·(5,3/15)² = 1,5 dB.
        las = _las_sintetico(self.tmp / "plano.las", -50, 760, crista=None)
        mos = self.ce.mosaico([las])
        med = [("ERM-08 PTP CAM", "5.8 GHz", *self._xy(mos, x), -60.0) for x in (150, 700)]
        res = {}
        for nome, kw in (("omni", {}), ("vert", {"abertura_vertical": 15}),
                         ("incl", {"abertura_vertical": 15, "inclinacao": 5})):
            _, pares, usados = self.ce.estimar(mos, [self._tx(altura_m=60, **kw)],
                                               ["5.8 GHz"], self.ce.PADROES, med)
            res[nome] = [p[3] for p in pares]
        self.assertAlmostEqual(res["omni"][0] - res["vert"][0], 20.0, delta=0.5)
        self.assertAlmostEqual(res["omni"][1] - res["vert"][1], 1.5, delta=0.5)
        # Inclinado 5° para baixo, o feixe aponta para quem está a 600 m.
        self.assertAlmostEqual(res["omni"][1] - res["incl"][1], 0.0, delta=0.3)
        self.assertEqual(usados[0]["abertura_v_usada"], {"5.8 GHz": 15})

    def test_ganho_e_abertura_vertical_por_banda(self):
        # Dual band (Rajant RFI-2450-5-7-NM): 5 dBi e 25° em 2,4 GHz; 7 dBi
        # e 15° em 5 GHz. A coluna da banda vale mais que a geral (6 dBi).
        import math as _m
        las = _las_sintetico(self.tmp / "plano.las", -50, 760, crista=None)
        mos = self.ce.mosaico([las])
        med = [("ERM-08 PTP CAM", b, *self._xy(mos, x), -60.0)
               for b in ("2.4 GHz", "5.8 GHz") for x in (200, 150)]
        tx = self._tx(altura_m=60, ganho_dbi=6, potencia={"2.4 GHz": 24.0, "5.8 GHz": 24.0},
                      ganho_banda={"2.4 GHz": 5, "5.8 GHz": 7},
                      abertura_v_banda={"2.4 GHz": 25, "5.8 GHz": 15})
        _, pares, usados = self.ce.estimar(mos, [tx], ["2.4 GHz", "5.8 GHz"],
                                           self.ce.PADROES, med)
        v = {(b, round(e)): est for (_n, b, _m_, est), e in
             zip(pares, [200, 150, 200, 150])}
        u = usados[0]
        self.assertEqual(u["ganho_usado"], {"2.4 GHz": 5, "5.8 GHz": 7})
        self.assertEqual(u["abertura_v_usada"], {"2.4 GHz": 25, "5.8 GHz": 15})
        # A 100 m e 56 m abaixo (29° de elevação): 20 dB a menos com 15°;
        # com 25°, 12·(29,2/25)² = 16,4 dB.
        for b, f, g, perda_v in (("2.4 GHz", 2437, 5, 16.4), ("5.8 GHz", 5785, 7, 20.0)):
            d3 = _m.hypot(100, 56)
            livre = 24 + g + 5 - 1 - (20 * _m.log10(d3) + 20 * _m.log10(f) - 27.55)
            self.assertAlmostEqual(v[(b, 200)], livre - perda_v, delta=0.6, msg=b)
        txt = self.ce._txt_antena(usados, self.ce.PADROES)
        self.assertIn("ganho 2.4 GHz: 5 dBi · 5.8 GHz: 7 dBi", txt)
        self.assertIn("abertura vertical 2.4 GHz: 25° · 5.8 GHz: 15°", txt)
        self.assertEqual(self.ce._txt_antena_tx(u), "omni · 2.4: 5 dBi 25° · 5.8: 7 dBi 15°")

    def test_meia_abertura_vertical_perde_3_db(self):
        self.assertEqual(list(self.ce.perda_vertical_db([0, -7.5, 7.5, -60], 15)),
                         [0.0, 3.0, 3.0, 20.0])

    def test_planilha_com_abertura_vertical_e_potencia_por_banda(self):
        cam = self.tmp / "infra.csv"
        val = {"nome": "ERM-08 PTP CAM", "lat": "-18,92", "lon": "-43,42", "altura_m": "6",
               "potencia_dbm": "24", "potencia_58_dbm": "20", "ganho_dbi": "6",
               "ganho_24_dbi": "5", "abertura_vertical": "15", "abertura_vertical_24": "25"}
        cam.write_text(";".join(self.ce.COLUNAS_INFRA) + "\n"
                       + ";".join(val.get(c, "") for c in self.ce.COLUNAS_INFRA) + "\n",
                       encoding="utf-8-sig")
        l = self.ce.ler_infraestrutura(cam)
        self.assertEqual((l[0]["abertura_vertical"], l[0]["potencia_banda"]),
                         (15.0, {"5.8 GHz": 20.0}))
        self.assertEqual((l[0]["ganho_banda"], l[0]["abertura_v_banda"]),
                         ({"2.4 GHz": 5.0}, {"2.4 GHz": 25.0}))
        t = self.ce.transmissores(None, l)[0]
        # A coluna da banda vale mais que a geral; a geral fica para a outra.
        self.assertEqual(t["potencia"], {"2.4 GHz": 24.0, "5.8 GHz": 20.0})
        self.assertEqual(t["abertura_vertical"], 15.0)

    def test_nome_com_espaco_no_fim_e_a_mesma_erb(self):
        # O BC|Commander guarda "ERB-02 " (com espaço); a planilha, "ERB-02".
        # Antes viravam duas ERB no cálculo, uma sem altura e outra sem GPS.
        cam = self.tmp / "infra.csv"
        cam.write_text("nome;lat;lon;altura_m;potencia_24_dbm;potencia_58_dbm\n"
                       "ERB-02;;;8;;\n"
                       "ERM-17;-18,5;-43,5;6;;\n", encoding="utf-8-sig")
        malha = {"10.1": {"nome": "ERB-02 ", "lat": -18.9, "lon": -43.4,
                          "wlans": [{"freq": 2437, "txpwr": 21}, {"freq": 5825, "txpwr": 29}]},
                 "10.2": {"nome": "ERM-17", "lat": -18.0, "lon": -43.0}}
        t = self.ce.transmissores(malha, self.ce.ler_infraestrutura(cam))
        self.assertEqual([(x["nome"], x["altura_m"], x["lat"]) for x in t],
                         [("ERB-02", 8.0, -18.9), ("ERM-17", 6.0, -18.5)])
        # A busca preenche o que está vazio e não toca no que foi digitado.
        self.assertEqual(self.ce.completar_infraestrutura(cam, malha), 0)
        l = self.ce.ler_infraestrutura(cam)
        self.assertEqual([(x["nome"], x["lat"], x["potencia_banda"]) for x in l],
                         [("ERB-02", -18.9, {"2.4 GHz": 21.0, "5.8 GHz": 29.0}),
                          ("ERM-17", -18.5, {})])
        self.assertEqual(l[0]["altura_m"], 8.0)

    def test_correcao_grande_demais_e_rejeitada(self):
        # +40 dB não é ganho de antena: é ERB/ERM no lugar errado, ou
        # altura ou potência erradas. Não se aplica, e o deck diz.
        pares = [("E", "5.8 GHz", -60.0, -100.0) for _ in range(30)]
        c = self.ce.calibrar(pares, ["5.8 GHz"], minimo=20, max_correcao=15)
        self.assertFalse(c["5.8 GHz"]["calibrado"])
        self.assertEqual((c["5.8 GHz"]["correcao"], c["5.8 GHz"]["rejeitada"]), (0.0, 40.0))
        self.assertIn("REJEITADA", self.ce._txt_calibracao(c["5.8 GHz"], self.ce.PADROES))

    def test_escala_continua_nas_cores_da_regua(self):
        import numpy as np
        c = self.ce.cor_continua(np.array([-120.0, -95.0, -64.0, -40.0, -75.0,
                                           -55.0, -87.5]))
        self.assertEqual(tuple(c[1].round()), (0x4A, 0x0E, 0x4E))
        self.assertEqual(tuple(c[0].round()), tuple(c[1].round()))   # abaixo, satura
        self.assertEqual(tuple(c[2].round()), (0x3E, 0xAD, 0x30))
        self.assertEqual(tuple(c[5].round()), (0x1E, 0x6B, 0x1E))
        self.assertEqual(tuple(c[3].round()), tuple(c[5].round()))   # acima, satura
        self.assertEqual(tuple(c[6].round()), (0x5C, 0x00, 0x00))
        # −75: entre o vermelho (FF0000) e o laranja (F26A00) da régua.
        self.assertTrue(0xF2 <= c[4][0] <= 0xFF and 0 < c[4][1] < 0x6A)

    def test_escala_continua_segue_a_regua_do_medido(self):
        # Cada cor da régua do RSSI aparece no calor, na mesma ordem: mudar
        # FAIXAS_KML muda o estimado junto, sem segunda tabela para esquecer.
        self.assertEqual([c for _v, c in self.ce._ANCORAS_CALOR],
                         [c for _l, c in rm.FAIXAS_KML["sinal"]])
        xs = [v for v, _c in self.ce._ANCORAS_CALOR]
        self.assertEqual(xs, sorted(xs))
        for v, cor in self.ce._ANCORAS_CALOR:
            self.assertEqual(rm.cor_da_leitura(round(v), "sinal"), cor, v)

    def test_calibracao_absorve_o_desvio_e_diz_o_erro(self):
        pares = [("E", "5.8 GHz", -60.0 + k % 3, -67.0 + k % 3) for k in range(30)]
        c = self.ce.calibrar(pares, ["5.8 GHz", "2.4 GHz"], minimo=20)
        self.assertEqual(c["5.8 GHz"]["correcao"], 7.0)
        self.assertEqual(c["5.8 GHz"]["rms"], 0.0)
        self.assertTrue(c["5.8 GHz"]["calibrado"])
        self.assertFalse(c["2.4 GHz"]["calibrado"])
        self.assertEqual(c["por_tx"][("E", "5.8 GHz")]["n"], 30)

    # ── ERB/ERM ──
    def test_planilha_com_virgula_decimal_e_proposta(self):
        cam = self.tmp / "infra.csv"
        cam.write_text("nome;lat;lon;altura_m;potencia_dbm;ganho_dbi;perda_cabo_db;"
                       "banda;azimute;abertura;proposta\n"
                       "ERM-08;-18,92;-43,42;12,5;23;8;2;5.8;90;60;\n"
                       "ERM-NOVA;-18,93;-43,41;15;;;;;;;sim\n", encoding="utf-8-sig")
        l = self.ce.ler_infraestrutura(cam)
        self.assertEqual((l[0]["lat"], l[0]["altura_m"], l[0]["banda"]),
                         (-18.92, 12.5, "5.8 GHz"))
        self.assertTrue(l[1]["proposta"])

    def test_planilha_editada_com_menos_colunas_continua_valendo(self):
        cam = self.tmp / "infra.csv"
        cam.write_text("nome,lat,lon,altura_m\nERM-08,-18.92,-43.42,12\n",
                       encoding="utf-8")
        self.assertEqual(self.ce.completar_infraestrutura(cam, None, {"ERM-28 PTP"}), 1)
        l = self.ce.ler_infraestrutura(cam)
        self.assertEqual([(x["nome"], x["altura_m"]) for x in l],
                         [("ERM-08", 12.0), ("ERM-28 PTP", None)])

    def test_planilha_salva_pelo_excel_em_windows_1252(self):
        # "CSV (separado por vírgulas)" do Excel no Windows grava em
        # Windows-1252, sem BOM. Um acento no nome derrubava a leitura.
        cam = self.tmp / "infra.csv"
        cam.write_bytes("nome;lat;lon;altura_m\n"
                        "ERB-02 Britagem Pátio;-18,92;-43,42;9,5\n".encode("cp1252"))
        l = self.ce.ler_infraestrutura(cam)
        self.assertEqual((l[0]["nome"], l[0]["altura_m"]), ("ERB-02 Britagem Pátio", 9.5))
        # E o que a busca acrescenta sai na mesma codificação do arquivo.
        self.assertEqual(self.ce.completar_infraestrutura(cam, None, {"ERM-28 Expansão"}), 1)
        self.assertEqual([x["nome"] for x in self.ce.ler_infraestrutura(cam)],
                         ["ERB-02 Britagem Pátio", "ERM-28 Expansão"])
        cam.read_bytes().decode("cp1252")

    def test_busca_completa_a_planilha_sem_apagar_nada(self):
        cam = self.tmp / "infra.csv"
        malha = {"10.188.97.80": {"nome": "ERM-08 PTP CAM", "lat": -18.92, "lon": -43.42,
                                  "wlans": [{"freq": 5785, "txpwr": 23}]},
                 "10.188.99.6": {"nome": "CA-1006", "lat": -18.9, "lon": -43.4}}
        self.assertEqual(self.ce.completar_infraestrutura(cam, malha, {"ERM-28 PTP"}), 2)
        txt = cam.read_text(encoding="utf-8-sig")
        # Potência na coluna da banda (5785 MHz → 5,8 GHz), não na geral.
        self.assertIn("ERM-08 PTP CAM;-18,9200000;-43,4200000;;;;23", txt)
        self.assertNotIn("CA-1006", txt)              # veículo não é ERB/ERM
        # A altura preenchida à mão fica; a busca de novo não duplica.
        cam.write_text(txt.replace("ERM-08 PTP CAM;-18,9200000;-43,4200000;;",
                                   "ERM-08 PTP CAM;-18,9200000;-43,4200000;14;"),
                       encoding="utf-8-sig")
        self.assertEqual(self.ce.completar_infraestrutura(cam, malha), 0)
        self.assertEqual(self.ce.ler_infraestrutura(cam)[0]["altura_m"], 14.0)

    def test_transmissores_planilha_manda_e_busca_completa(self):
        malha = {"ip": {"nome": "ERM-08", "lat": -18.0, "lon": -43.0,
                        "wlans": [{"freq": 2437, "txpwr": 20}, {"freq": 5785, "txpwr": 24}]}}
        infra = [{"nome": "ERM-08", "lat": -18.5, "lon": None, "altura_m": 12,
                  "potencia_dbm": None, "ganho_dbi": None, "perda_cabo_db": None,
                  "banda": None, "azimute": None, "abertura": None, "proposta": False}]
        t = self.ce.transmissores(malha, infra)[0]
        self.assertEqual((t["lat"], t["lon"], t["altura_m"]), (-18.5, -43.0, 12))
        self.assertEqual(t["potencia"], {"2.4 GHz": 20.0, "5.8 GHz": 24.0})

    # ── o relatório ──
    def _gerar(self):
        import json as _j, sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        cap = self.tmp / "captura.json"
        cap.write_text(_j.dumps(_captura_sintetica()), encoding="utf-8")
        tif = _tif_utm(self.tmp / "Cava Norte.tif", -20, 700, px=1.0)
        (self.tmp / "infraestrutura.csv").write_text(
            "nome;lat;lon;altura_m\n"
            f"ERM-08 PTP CAM;{_LAT0:.7f};{_LON0 + 100 / _KX:.7f};12\n",
            encoding="utf-8-sig")
        return sm.gerar([str(cap)], str(self.tmp / "saida"), aviso=lambda t: None,
                        areas=[tif, self.las])

    def test_deck_proprio_com_o_mapa_sobre_o_tif(self):
        from pptx import Presentation
        feitos = self._gerar()
        decks = [f for f in feitos if f.name.startswith("Cobertura_Estimada_")]
        self.assertEqual(len(decks), 1)
        p = Presentation(decks[0])
        tits = [rm._titulo_do_slide(s) for s in p.slides]
        self.assertIn("Premissas da estimativa", tits)
        self.assertIn("Cava Norte", tits)                        # a abertura da área
        self.assertIn("Cava Norte · ERM-08 PTP CAM — 2.4 GHz", tits)
        pag = [s for s in p.slides
               if rm._titulo_do_slide(s) == "Cava Norte · Conjunto das ERB/ERM — 2.4 GHz"]
        self.assertTrue(pag, tits)
        self.assertTrue([sh for sh in pag[0].shapes if sh.shape_type == 13])
        textos = " ".join(sh.text_frame.text for sh in pag[0].shapes if sh.has_text_frame)
        self.assertIn("ESTIMATIVA", textos)
        self.assertIn("Imagem: Cava Norte.tif", textos)
        # O laudo continua sendo só medição.
        laudo = [f for f in feitos if f.name.startswith("Site_Survey_")][0]
        self.assertFalse([s for s in Presentation(laudo).slides
                          if "Cobertura estimada" in rm._titulo_do_slide(s)])

    def test_calibracao_com_o_survey_vai_para_as_premissas(self):
        from pptx import Presentation
        feitos = self._gerar()
        p = Presentation([f for f in feitos if f.name.startswith("Cobertura_Estimada_")][0])
        prem = [s for s in p.slides if rm._titulo_do_slide(s) == "Premissas da estimativa"][0]
        celulas = [c.text for sh in prem.shapes if getattr(sh, "has_table", False)
                   and sh.has_table for lin in sh.table.rows for c in lin.cells]
        cal = [c for c in celulas if "leituras" in c and "survey" in c or "REJEITADA" in c]
        self.assertTrue(cal, celulas)

    def test_geotiff_da_estimativa_em_dbm(self):
        import rasterio, numpy as np
        self._gerar()
        with rasterio.open(self.tmp / "saida" / "estimativa" /
                           "cobertura_estimada_24GHz.tif") as d:
            v = d.read(1)
            self.assertEqual(d.dtypes[0], "float32")
            self.assertEqual(d.crs.to_epsg(), 31983)
        v = v[np.isfinite(v)]
        self.assertTrue(v.size)
        # Atrás das cristas o estimado cai muito; perto da antena, nunca acima de 0.
        self.assertTrue(float(v.max()) < 0, float(v.max()))
        self.assertLess(float(v.min()), -80)
        est = self.tmp / "saida" / "estimativa"
        self.assertTrue((est / "Cava-Norte" / "conjunto_24GHz.tif").exists())
        self.assertTrue((est / "Cava-Norte" / "ERM-08-PTP-CAM_24GHz.tif").exists())
        with rasterio.open(est / "ERB-ERM" / "ERM-08-PTP-CAM_24GHz.tif") as d:
            self.assertEqual(d.dtypes[0], "float32")        # em dBm, por ERB/ERM

    def test_erb_fora_da_area_nao_entra_nela(self):
        import json as _j, sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        from pptx import Presentation
        cap = self.tmp / "captura.json"
        cap.write_text(_j.dumps(_captura_sintetica()), encoding="utf-8")
        tif = _tif_utm(self.tmp / "Cava Norte.tif", -20, 700, px=1.0)
        # A 745 m: no terreno do LAS, fora da elipse da imagem.
        (self.tmp / "infraestrutura.csv").write_text(
            "nome;lat;lon;altura_m\n"
            f"ERM-08 PTP CAM;{_LAT0:.7f};{_LON0 + 745 / _KX:.7f};12\n",
            encoding="utf-8-sig")
        ditos = []
        feitos = sm.gerar([str(cap)], str(self.tmp / "saida"), aviso=ditos.append,
                          areas=[tif, self.las])
        p = Presentation([f for f in feitos if f.name.startswith("Cobertura_Estimada_")][0])
        tits = [rm._titulo_do_slide(s) for s in p.slides]
        self.assertFalse([t for t in tits if t.startswith("Cava Norte · ")], tits)
        textos = " ".join(sh.text_frame.text for s in p.slides for sh in s.shapes
                          if sh.has_text_frame)
        self.assertIn("nenhuma ERB/ERM dentro da área", textos)

    def test_mapa_de_calor_tem_a_linha_do_requisito(self):
        import numpy as np
        tif = _tif_utm(self.tmp / "Cava Norte.tif", -20, 700, px=1.0)
        area = rm.carregar_areas([tif])[0]
        fundo = rm.fundo_da_area(area)
        mos = self.ce.mosaico([self.las])
        grade = self.ce.GradeDaArea(area, fundo, mos)
        h, w = fundo["rgb"].shape[:2]
        val = np.tile(np.linspace(-90, -60, w, dtype="float32"), (h, 1))
        mapa = self.ce.mapa_de_calor(grade, val, [])
        brancos = (mapa[..., 0] == 255) & (mapa[..., 1] == 255) & (mapa[..., 2] == 255)
        self.assertGreater(int(brancos.sum()), h // 4)
        # O relevo sombreia: a crista não sai da mesma cor do chão plano.
        self.assertGreater(float(grade.sombra.max() - grade.sombra.min()), 0.1)

    def test_sem_erb_com_posicao_nao_gera_e_diz(self):
        import json as _j, sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent))
        import survey_meshmapper as sm
        cap = self.tmp / "captura.json"
        cap.write_text(_j.dumps(_captura_sintetica()), encoding="utf-8")
        ditos = []
        feitos = sm.gerar([str(cap)], str(self.tmp / "saida"), aviso=ditos.append,
                          areas=[self.las])
        self.assertFalse([f for f in feitos if f.name.startswith("Cobertura_Estimada_")])
        self.assertTrue([d for d in ditos if "nenhuma ERB/ERM com posição" in d], ditos)
        # A planilha nasce com as ERB/ERM que o survey ouviu, para preencher.
        self.assertIn("ERM-08 PTP CAM", (self.tmp / "infraestrutura.csv").read_text(
            encoding="utf-8-sig"))

    def test_build_leva_o_laspy_e_o_modulo(self):
        aqui = Path(__file__).resolve().parent
        spec = (aqui / "build" / "site_survey.spec").read_text(encoding="utf-8")
        self.assertIn('"cobertura_estimada"', spec)
        self.assertIn('collect_submodules("laspy")', spec)
        bat = (aqui / "build" / "gerar_exe_site_survey.bat").read_text(encoding="utf-8")
        self.assertIn("laspy[lazrs]", bat)
        jan = (aqui / "site_survey.py").read_text(encoding="utf-8")
        self.assertIn("*.las *.laz", jan)
        self.assertIn('text="ERB/ERM…"', jan)


# ══════════════════════════════════════════════════════════════════
# CONFERÊNCIA DO CÁLCULO DA COBERTURA
#
# O modelo contra contas feitas à mão, em terrenos montados direto em
# matriz (onde se sabe a resposta), e o cálculo rápido (polar, guardado em
# 1 byte) contra um cálculo independente, ponto a ponto, pelo perfil reto
# antena → veículo — inclusive pelos dois métodos de referência da ITU-R
# P.526 para várias cristas (Deygout e Bullington).
# ══════════════════════════════════════════════════════════════════
_R_TERRA = 6371000.0


def _mos_np(z, chao=None, cel=3.0):
    """Terreno direto de matrizes (linha 0 = norte), em SIRGAS 2000 / UTM 23S."""
    import numpy as np
    from affine import Affine
    from rasterio.crs import CRS
    z = np.asarray(z, dtype="float32")
    return {"z": z, "chao": z.copy() if chao is None else np.asarray(chao, dtype="float32"),
            "transform": Affine(cel, 0, 600000.0, 0, -cel, 7900000.0),
            "crs": CRS.from_epsg(31983), "arquivos": [], "caminhos": []}


def _centro(mos, col, lin):
    tr = mos["transform"]
    return tr.c + (col + 0.5) * tr.a, tr.f + (lin + 0.5) * tr.e


def _fspl(d_m, f_mhz):
    """Espaço livre na forma de livro (d em km)."""
    import math
    return 20 * math.log10(d_m / 1000.0) + 20 * math.log10(f_mhz) + 32.45


def _j_itu(nu):
    import math
    return 6.9 + 20 * math.log10(math.sqrt((nu - 0.1) ** 2 + 1) + nu - 0.1) if nu > -0.78 else 0.0


def _j_exato(nu):
    """Gume de faca pela integral de Fresnel, sem aproximação."""
    import numpy as np
    from scipy.special import fresnel
    S, C = fresnel(np.asarray(nu, dtype="float64"))
    return -20 * np.log10(np.sqrt((0.5 - C) ** 2 + (0.5 - S) ** 2) / np.sqrt(2.0))


def _perfil_reto(mos, x0, y0, h_tx, x, y, prm):
    """O perfil antena → veículo pela linha reta, amostrado a meia célula
    (independente do polar do cálculo rápido): (D, d, z, h_rx), com a
    curvatura da Terra e a zona livre do mastro."""
    import math, numpy as np
    tr = mos["transform"]; ny, nx = mos["z"].shape
    kR = prm["k"] * _R_TERRA
    D = math.hypot(x - x0, y - y0)
    n = max(2, int(D / (abs(tr.a) / 2)))
    t = np.arange(1, n) / n
    d = t * D

    def amostra(g, xs, ys):
        c = np.floor((xs - tr.c) / tr.a).astype(int); l = np.floor((ys - tr.f) / tr.e).astype(int)
        ok = (c >= 0) & (c < nx) & (l >= 0) & (l < ny)
        out = np.full(np.shape(xs), np.nan)
        out[ok] = g[l[ok], c[ok]]
        return out
    xs, ys = x0 + t * (x - x0), y0 + t * (y - y0)
    z = amostra(mos["z"], xs, ys)
    z = np.where(d <= prm["raio_livre_mastro_m"], amostra(mos["chao"], xs, ys), z)
    z = z - d ** 2 / (2 * kR)
    h_rx = amostra(mos["chao"], np.array([x]), np.array([y]))[0] + prm["altura_rx_m"] - D ** 2 / (2 * kR)
    return D, d, z, h_rx


def _deygout(d, z, D, h_tx, h_rx, lam, nivel=0, mesma=10.0):
    """Deygout de livro: a crista de maior ν e, em cada lado, a de maior ν
    do sub-trecho (até 3 cristas). O que está a menos de `mesma` metros da
    principal é o mesmo obstáculo (um muro de 3 m amostrado a cada 1,5 m
    virava duas cristas e somava ~11 dB)."""
    import numpy as np
    if d.size == 0 or not np.isfinite(z).any():
        return 0.0
    nu = (z - (h_tx + (h_rx - h_tx) * d / D)) * np.sqrt(2.0 * D / (lam * d * (D - d)))
    i = int(np.nanargmax(nu))
    if not nu[i] > -0.78:
        return 0.0
    L = _j_itu(float(nu[i]))
    if nivel == 0:
        a = d < d[i] - mesma
        b = d > d[i] + mesma
        L += _deygout(d[a], z[a], d[i], h_tx, z[i], lam, 1)
        L += _deygout(d[b] - d[i], z[b], D - d[i], z[i], h_rx, lam, 1)
    return L


def _bullington(d, z, D, h_tx, h_rx, lam):
    """ITU-R P.526, método geral (Bullington): uma crista equivalente no
    encontro dos horizontes da antena e do veículo."""
    import math, numpy as np
    s_tim = np.nanmax((z - h_tx) / d)
    s_tr = (h_rx - h_tx) / D
    if s_tim < s_tr:
        return _j_itu(float(np.nanmax((z - (h_tx + s_tr * d)) * np.sqrt(2 * D / (lam * d * (D - d))))))
    s_rim = np.nanmax((z - h_rx) / (D - d))
    db = (h_rx - h_tx + s_rim * D) / (s_tim + s_rim)
    hb = h_tx + s_tim * db - (h_tx * (D - db) + h_rx * db) / D
    return _j_itu(float(hb * math.sqrt(2 * D / (lam * db * (D - db)))))


def _mesmo_metodo(d, z, D, h_tx, h_rx, lam, seps=(10.0, 30.0, 100.0)):
    """O método do cálculo rápido refeito no perfil reto: A = horizonte da
    antena; B = o horizonte visto do topo de A procurado a partir de 10, 30
    e 100 m dele, o de maior ν; Deygout com as duas. Separa o erro da
    amostragem polar do erro do método."""
    import math, numpy as np
    s = (z - h_tx) / d
    i = int(np.nanargmax(s))
    s_rx = (h_rx - h_tx) / D
    nuA = d[i] * (s[i] - s_rx) * math.sqrt(2 * (1 / d[i] + 1 / max(D - d[i], 1e-3)) / lam)
    t_rx = (h_rx - z[i]) / (D - d[i])
    nuB2, B = -math.inf, None
    for sep in seps:
        m = (d - d[i]) >= sep
        if not (m.any() and np.isfinite(z[m]).any()):
            continue
        t = (z[m] - z[i]) / (d[m] - d[i])
        j = int(np.nanargmax(t))
        dB, zB = d[m][j], z[m][j]
        a1 = dB - d[i]
        nu = a1 * (t[j] - t_rx) * math.sqrt(2 * (1 / a1 + 1 / max(D - dB, 1e-3)) / lam)
        if nu > nuB2:
            nuB2, B = nu, (dB, zB)
    nuB1 = nuA2 = -math.inf
    if B is not None:
        dB, zB = B
        nuB1 = (zB - (h_tx + s_rx * dB)) * math.sqrt(2 * (1 / dB + 1 / max(D - dB, 1e-3)) / lam)
        nuA2 = (z[i] - (h_tx + (zB - h_tx) * d[i] / dB)) * math.sqrt(
            2 * (1 / d[i] + 1 / (dB - d[i])) / lam)
    p, s2 = (nuB1, nuA2) if nuB1 > nuA else (nuA, nuB2)
    return _j_itu(p) + (_j_itu(s2) if p > 0 else 0.0)


class TestConferenciaDoCalculo(unittest.TestCase):
    """Cada parte do modelo contra a conta à mão."""

    def setUp(self):
        try:
            import rasterio, scipy  # noqa: F401
        except ImportError:
            self.skipTest("rasterio/scipy ausentes")
        import cobertura_estimada as ce
        self.ce = ce
        self.prm = dict(ce.PADROES)

    def _plano(self, nx=420, ny=21, z0=900.0):
        import numpy as np
        return np.full((ny, nx), z0, dtype="float32")

    def _perda(self, mos, col, lin, h_tx, k, banda="5.8 GHz", prm=None):
        """A perda no raio 0 (para o leste), no passo k = (k+1)·célula."""
        prm = prm or self.prm
        geo = self.ce._geometria(mos, _centro(mos, col, lin), h_tx, prm)
        return float(self.ce.perda_caminho_db(geo, self.ce.FREQ_MHZ[banda])[0, k]), geo

    def _alturas(self, d, z_tx_chao, h_tx, z_rx_chao, prm=None):
        prm = prm or self.prm
        kR = prm["k"] * _R_TERRA
        return h_tx, z_rx_chao + prm["altura_rx_m"] - d ** 2 / (2 * kR)

    # ── espaço livre e gume de faca ──
    def test_espaco_livre_e_a_formula_de_livro(self):
        import math
        # Âncora fixa: 1 km em 2437 MHz são 100,19 dB.
        self.assertAlmostEqual(_fspl(1000, 2437), 100.19, delta=0.01)
        mos = _mos_np(self._plano())
        prm = dict(self.prm, raio_m=1200.0)
        for k in (32, 99, 332):
            d = (k + 1) * 3.0
            for b in ("2.4 GHz", "5.8 GHz"):
                perda, geo = self._perda(mos, 10, 10, 950.0, k, b, prm)
                _, h_rx = self._alturas(d, 900, 950, 900, prm)
                esperado = _fspl(math.hypot(d, h_rx - 950.0), self.ce.FREQ_MHZ[b])
                self.assertAlmostEqual(perda, esperado, delta=0.02, msg=(k, b))

    def test_j_de_nu_segue_a_integral_de_fresnel(self):
        import numpy as np
        nu = np.linspace(-0.7, 25, 3000)
        erro = self.ce.perda_difracao_db(nu) - _j_exato(nu)
        self.assertLess(float(np.abs(erro).max()), 0.2)
        self.assertAlmostEqual(float(_j_exato([0.0])[0]), 6.02, delta=0.01)
        self.assertEqual(float(self.ce.perda_difracao_db([-0.8])[0]), 0.0)

    def test_uma_crista_bate_com_a_conta_a_mao(self):
        import math
        z = self._plano()
        z[:, 110] = 920.0                   # muro de 20 m a 300 m da antena (col 10)
        mos = _mos_np(z, self._plano())
        kR = self.prm["k"] * _R_TERRA
        for b in ("2.4 GHz", "5.8 GHz"):
            lam = 299.792458 / self.ce.FREQ_MHZ[b]
            perda, _ = self._perda(mos, 10, 10, 906.0, 199, b)       # veículo a 600 m
            h_rx = 904.0 - 600.0 ** 2 / (2 * kR)
            h = (920.0 - 300.0 ** 2 / (2 * kR)) - (906.0 + (h_rx - 906.0) * 0.5)
            nu = h * math.sqrt(2 / lam * (1 / 300.0 + 1 / 300.0))
            livre = _fspl(math.hypot(600.0, h_rx - 906.0), self.ce.FREQ_MHZ[b])
            self.assertAlmostEqual(perda, livre + _j_itu(nu), delta=0.05, msg=b)
            self.assertAlmostEqual(perda, livre + float(_j_exato([nu])[0]), delta=0.25, msg=b)
            self.assertGreater(nu, 3)

    def _duas(self, h1, h2, col2):
        import math
        z = self._plano()
        z[:, 110] = 900.0 + h1
        z[:, col2] = 900.0 + h2
        mos = _mos_np(z, self._plano())
        perda, _ = self._perda(mos, 10, 10, 906.0, 199)
        D, d, zz, h_rx = _perfil_reto(mos, *_centro(mos, 10, 10), 906.0,
                                      *_centro(mos, 210, 10), self.prm)
        lam = 299.792458 / 5785.0
        return perda - _fspl(math.hypot(D, h_rx - 906.0), 5785.0), \
            _deygout(d, zz, D, 906.0, h_rx, lam), _bullington(d, zz, D, 906.0, h_rx, lam)

    def test_duas_cristas_seguem_o_deygout(self):
        # 1ª é a principal (30 m a 300 m); a 2ª (20 m a 500 m) barra a
        # linha do topo da 1ª até o veículo.
        dif, dey, bul = self._duas(30.0, 20.0, 176)
        self.assertAlmostEqual(dif, dey, delta=0.3)
        self.assertGreater(dif, bul)
        # 2ª mais alta que a 1ª (borda baixa e depois uma pilha): a 2ª vira
        # a principal. Antes, medir a 2ª do topo da 1ª dava ~15 dB a mais
        # que o Deygout e ~28 dB a mais que o Bullington.
        dif, dey, bul = self._duas(20.0, 25.0, 160)
        self.assertAlmostEqual(dif, dey, delta=0.3)
        self.assertLess(dif, dey + 0.3)
        self.assertGreater(dif, bul)

    def test_crista_perto_nao_esconde_a_maior_depois(self):
        import math
        # Muro largo (18 m, topo plano) a 300 m e outro igual a 500 m. O
        # canto de trás do 1º é o horizonte visto do topo dele e escondia o
        # 2º: o veículo a 600 m saía com a perda de um muro só.
        def perda(cols):
            z = self._plano()
            for c in cols:
                z[:, c] = 920.0
            mos = _mos_np(z, self._plano())
            return self._perda(mos, 10, 10, 906.0, 199)[0]
        um = perda(range(110, 117))
        dois = perda(list(range(110, 117)) + list(range(176, 183)))
        self.assertGreater(dois - um, 8)
        # E o canto de trás do muro largo também é crista (a 5,8 GHz a zona
        # de Fresnel ali tem ~1 m): mais perda que o muro fino.
        self.assertGreater(um - perda([110]), 5)

    def test_curvatura_da_terra(self):
        import math, numpy as np
        # Antena e veículo a 10 m; crista de 9,5 m a 6 km, no meio de 12 km.
        # Em Terra plana ela fica 0,5 m ABAIXO da linha (ν < 0, ~5,5 dB);
        # com k = 4/3 o bojo no meio, 6 km·6 km / 2kR = 2,12 m, a põe
        # 1,62 m ACIMA. (Terra lisa além do horizonte não é caso de gume
        # de faca — e a 3 km de raio, com mastro de 6 m, não acontece.)
        z = np.zeros((3, 520), dtype="float32")
        z[:, 201] = 9.5
        mos = _mos_np(z, np.zeros_like(z), cel=30.0)
        base = dict(self.prm, raio_m=15000.0, altura_rx_m=10.0)
        lam = 299.792458 / 5785.0
        for k, h in ((4 / 3, 9.5 + 6000.0 ** 2 / (2 * 4 / 3 * _R_TERRA) - 10.0), (1e9, -0.5)):
            perda, _ = self._perda(mos, 1, 1, 10.0, 399, prm=dict(base, k=k))
            nu = h * math.sqrt(2 / lam * (2 / 6000.0))
            h_rx = 10.0 - 12000.0 ** 2 / (2 * k * _R_TERRA)
            esperado = _fspl(math.hypot(12000.0, h_rx - 10.0), 5785.0) + _j_itu(nu)
            self.assertAlmostEqual(perda, esperado, delta=0.05, msg=k)
        com, _ = self._perda(mos, 1, 1, 10.0, 399, prm=dict(base, k=4 / 3))
        sem, _ = self._perda(mos, 1, 1, 10.0, 399, prm=dict(base, k=1e9))
        self.assertAlmostEqual(com - sem, 2.1, delta=0.2)

    def test_setor_e_diagrama_vertical(self):
        import numpy as np
        ce = self.ce
        self.assertEqual(list(ce.perda_setor_db(np.array([90.0, 60.0, 120.0, 270.0, 30.0]), 90.0, 60.0)),
                         [0.0, 3.0, 3.0, 20.0, 12.0])
        # Rumo passa pelo norte: 350° e 10° estão a 20° um do outro.
        self.assertAlmostEqual(float(ce.perda_setor_db(np.array([350.0]), 10.0, 40.0)[0]), 3.0)
        # Inclinado 5° para baixo: quem está 5° abaixo fica no centro do feixe.
        self.assertEqual(float(ce.perda_vertical_db(np.array([-5.0]), 10.0, 5.0)[0]), 0.0)
        self.assertEqual(float(ce.perda_vertical_db(np.array([5.0]), 10.0, 5.0)[0]), 12.0)

    # ── o que o LAS traz ──
    def test_mastro_nao_barra_a_propria_antena(self):
        import math
        z = self._plano()
        z[9:12, 9:12] = 908.0              # torre/contêiner: 8 m em volta da antena
        mos = _mos_np(z, self._plano())
        livre = _fspl(math.hypot(300.0, self._alturas(300.0, 900, 906, 900)[1] - 906.0), 5785.0)
        com, _ = self._perda(mos, 10, 10, 906.0, 99)
        self.assertAlmostEqual(com, livre, delta=0.05)
        sem, _ = self._perda(mos, 10, 10, 906.0, 99, prm=dict(self.prm, raio_livre_mastro_m=0.0))
        self.assertGreater(sem, livre + 15)

    def test_veiculo_no_chao_debaixo_da_copa(self):
        import math, numpy as np
        z = self._plano(); chao = self._plano()
        z[:, 190:231] = 915.0              # mata de 15 m de 540 m a 663 m
        mos = _mos_np(z, chao)
        livre = _fspl(math.hypot(600.0, self._alturas(600.0, 900, 906, 900)[1] - 906.0), 5785.0)
        no_chao, geo = self._perda(mos, 10, 10, 906.0, 199)
        # A antena do veículo fica 4 m acima do CHÃO, e a copa na frente barra.
        self.assertGreater(no_chao, livre + 20)
        e = float(self.ce.elevacao_graus(geo)[0, 199])
        h_rx = self._alturas(600.0, 900, 906, 900)[1]
        self.assertAlmostEqual(e, math.degrees(math.asin((h_rx - 906.0) / math.hypot(600, h_rx - 906))),
                               delta=0.01)
        # Sem o chão (só a superfície), o veículo "subiria" na copa.
        so_sup, _ = self._perda(_mos_np(z), 10, 10, 906.0, 199)
        self.assertLess(so_sup, livre + 7)

    def test_ponto_meia_celula_fora_do_terreno_fica_de_fora(self):
        import numpy as np
        mos = _mos_np(self._plano(nx=60, ny=21))
        geo = self.ce._geometria(mos, _centro(mos, 2, 10), 906.0, dict(self.prm, raio_m=300.0))
        # Raio para oeste (180°): a antena está a 7,5 m da borda; o passo
        # de 9 m já cai fora — antes o int() truncava −0,5 para 0.
        oeste = geo["n_rad"] // 2
        self.assertTrue(bool(geo["ok"][oeste, 1]))           # 6 m: dentro
        self.assertFalse(bool(geo["ok"][oeste, 2]))          # 9 m: fora
        self.assertTrue(np.isnan(self.ce.perda_caminho_db(geo, 5785.0)[oeste, 2]))

    # ── o cálculo rápido contra o ponto a ponto ──
    def test_rapido_bate_com_o_perfil_ponto_a_ponto_numa_cava(self):
        import math, numpy as np
        import cobertura_projeto as cp
        ce = self.ce
        cel, n = 3.0, 320
        ix = (np.arange(n) + 0.5) * cel - n * cel / 2
        E, N = np.meshgrid(ix, -ix)
        r = np.sqrt((E / 300.0) ** 2 + (N / 220.0) ** 2)
        t = np.clip((1 - r) / 0.75 * 10, 0, 10); kb = np.floor(t); fb = t - kb
        z = np.where(r < 1, 900.0 - 10 * (kb + np.minimum(fb / 0.4, 1.0)),
                     900.0 + 3 * np.sin(E / 90.0)).astype("float32")
        mos = _mos_np(z, z.copy(), cel)
        prm = dict(self.prm, raio_m=480.0)
        col, lin = n // 2, int((n * cel / 2 - 250.0) / cel)     # na borda norte
        xy = _centro(mos, col, lin)
        h_tx = float(z[lin, col]) + 6.0
        geo = ce._geometria(mos, xy, h_tx, prm)
        c = cp.Calculo(xy, h_tx, geo["n_rad"], geo["K"], geo["cel"],
                       {b: cp._q_perda(ce.perda_caminho_db(geo, ce.FREQ_MHZ[b])) for b in cp.BANDAS},
                       cp._q_elev(ce.elevacao_graus(geo)), "t")
        pj = cp.Projeto.__new__(cp.Projeto); pj.prm = prm
        rng = np.random.default_rng(5)
        ang = rng.uniform(0, 2 * math.pi, 900); dist = rng.uniform(25, 470, 900)
        xs, ys = xy[0] + dist * np.cos(ang), xy[1] + dist * np.sin(ang)
        dentro = (np.abs(xs - 600000 - n * cel / 2) < n * cel / 2 - 3) & \
                 (np.abs(ys - 7900000 + n * cel / 2) < n * cel / 2 - 3)
        xs, ys = xs[dentro][:500], ys[dentro][:500]
        lam = 299.792458 / 5785.0
        rap = pj._perda_nos_pontos(c, "5.8 GHz", xs, ys, 0.0, 0.0, None)
        mesmo, dey, bul, livre = [], [], [], []
        for x, y in zip(xs, ys):
            D, d, zz, h_rx = _perfil_reto(mos, xy[0], xy[1], h_tx, x, y, prm)
            fs = _fspl(math.hypot(D, h_rx - h_tx), 5785.0)
            livre.append(fs)
            mesmo.append(fs + _mesmo_metodo(d, zz, D, h_tx, h_rx, lam))
            dey.append(fs + _deygout(d, zz, D, h_tx, h_rx, lam))
            bul.append(fs + _bullington(d, zz, D, h_tx, h_rx, lam))
        mesmo, dey, bul, livre = map(np.array, (mesmo, dey, bul, livre))
        # O 1 byte guarda até 167 dB (−130 dBm, muito abaixo do mapa).
        ok = np.isfinite(rap) & (rap < 166) & (mesmo < 166) & (np.maximum(dey, bul) < 166)
        self.assertGreater(int(ok.sum()), 250)
        e = np.abs(rap[ok] - mesmo[ok])
        self.assertLess(float(np.median(e)), 0.5)             # a amostragem polar
        self.assertLess(float(np.percentile(e, 90)), 4.0)
        # Na visada, espaço livre.
        vis = ok & (dey - livre < 0.5)
        self.assertGreater(int(vis.sum()), 30)
        self.assertLess(float(np.percentile(np.abs(rap[vis] - livre[vis]), 90)), 0.5)
        # E o método fica entre as duas referências da ITU-R P.526.
        lo, hi = np.minimum(dey, bul)[ok] - 3, np.maximum(dey, bul)[ok] + 3
        entre = float(np.mean((rap[ok] >= lo) & (rap[ok] <= hi)))
        self.assertGreater(entre, 0.85, entre)
        self.assertLess(abs(float(np.median(rap[ok] - bul[ok]))), 1.0)


def _las_relevo(caminho, z_de, lado_m=450.0, passo=2.0, copa_de=None):
    """LAS em SIRGAS 2000 / UTM 23S em volta de (_LAT0, _LON0): chão
    z_de(e, n) (metros a leste e ao norte da origem), classe 2; copa
    (classe 5) onde copa_de(e, n) > 0. Devolve (caminho, origem UTM)."""
    import numpy as np, laspy
    from rasterio.warp import transform as wt
    from rasterio.crs import CRS
    ox, oy = wt("EPSG:4326", "EPSG:31983", [_LON0], [_LAT0])
    e, n = np.meshgrid(np.arange(-lado_m, lado_m, passo), np.arange(-lado_m, lado_m, passo))
    e, n = e.ravel(), n.ravel()
    z = z_de(e, n)
    xs, ys, zs, cl = [e], [n], [z], [np.full(e.shape, 2, np.uint8)]
    if copa_de is not None:
        h = copa_de(e, n); m = h > 0
        xs.append(e[m]); ys.append(n[m]); zs.append(z[m] + h[m])
        cl.append(np.full(int(m.sum()), 5, np.uint8))
    xs, ys, zs, cl = map(np.concatenate, (xs, ys, zs, cl))
    hd = laspy.LasHeader(point_format=3, version="1.4")
    hd.offsets = [ox[0] - lado_m, oy[0] - lado_m, 0]; hd.scales = [0.01, 0.01, 0.01]
    hd.vlrs.append(laspy.vlrs.known.WktCoordinateSystemVlr(CRS.from_epsg(31983).to_wkt()))
    l = laspy.LasData(hd); l.x, l.y, l.z = xs + ox[0], ys + oy[0], zs
    l.classification = cl
    l.write(str(caminho))
    return str(caminho), (ox[0], oy[0])


def _latlon_utm(x, y):
    from rasterio.warp import transform as wt
    lo, la = wt("EPSG:31983", "EPSG:4326", [x], [y])
    return la[0], lo[0]


class TestProjetoCobertura(unittest.TestCase):
    """O programa inteiro: projeto, vista, composição, calibração, planilha,
    cache e o servidor local."""

    @classmethod
    def setUpClass(cls):
        try:
            import rasterio, laspy, scipy  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("rasterio/laspy/scipy ausentes")
        import numpy as np
        cls.base = Path(tempfile.mkdtemp())
        # Plano a 900 m com um muro de 30 m de 150 a 160 m AO NORTE da ERM-01.
        muro = lambda e, n: np.where((n >= 150) & (n <= 160) & (np.abs(e) <= 220), 930.0, 900.0)
        cls.las, (cls.ox, cls.oy) = _las_relevo(cls.base / "Pátio Norte.las", muro)
        la1, lo1 = _latlon_utm(cls.ox, cls.oy)
        la2, lo2 = _latlon_utm(cls.ox - 250, cls.oy - 200)
        cls.csv = cls.base / "infraestrutura.csv"
        cls.csv.write_text(
            "nome;lat;lon;altura_m;potencia_24_dbm;potencia_58_dbm;ganho_24_dbi;ganho_58_dbi;"
            "abertura_vertical_24;abertura_vertical_58;observacao\n"
            f"ERM-01;{la1:.8f};{lo1:.8f};6;23;24;5;7;25;15;mastro novo\n"
            f"ERB-01;{la2:.8f};{lo2:.8f};8;23;24;5;7;25;15;\n".replace(".", ","),
            encoding="utf-8-sig")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, True)

    def setUp(self):
        import cobertura_projeto as cp
        self.cp = cp
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        antes = os.getcwd(); os.chdir(self.tmp)
        self.addCleanup(os.chdir, antes)

    def _projeto(self, pasta=None):
        p = self.cp.Projeto(pasta or self.tmp)
        p.prm["raio_m"] = 700.0
        if not p.arquivos:
            p.adicionar([self.las, str(self.csv)])
        p.abrir()
        return p

    def _px(self, p, v, de, dn):
        la, lo = _latlon_utm(self.ox + de, self.oy + dn)
        x, y = v.px_de(la, lo)
        return int(round(x)), int(round(y))

    def test_sombra_do_muro_fica_ao_norte_na_imagem(self):
        import numpy as np
        p = self._projeto()
        v = p.vista("a0")
        p.compor("a0", "5.8 GHz", ["ERM-01"])
        val = p._comp["a0"]["val"]
        pts = {k: self._px(p, v, *dd) for k, dd in
               {"N": (0, 300), "S": (0, -300), "L": (300, 0), "O": (-300, 0), "ERM": (0, 0)}.items()}
        # Norte é para cima na imagem, leste para a direita.
        self.assertLess(pts["N"][1], pts["ERM"][1]); self.assertGreater(pts["S"][1], pts["ERM"][1])
        self.assertGreater(pts["L"][0], pts["ERM"][0]); self.assertLess(pts["O"][0], pts["ERM"][0])
        # A grade da vista sabe onde cada pixel está no terreno.
        for k, (x, y) in pts.items():
            de, dn = {"N": (0, 300), "S": (0, -300), "L": (300, 0), "O": (-300, 0), "ERM": (0, 0)}[k]
            self.assertLess(abs(v.grade.X[y, x] - (self.ox + de)), 3 * v.grade.m_px, k)
            self.assertLess(abs(v.grade.Y[y, x] - (self.oy + dn)), 3 * v.grade.m_px, k)
        s = {k: float(val[y, x]) for k, (x, y) in pts.items() if k != "ERM"}
        self.assertLess(s["N"], s["S"] - 15, s)               # atrás do muro
        self.assertLess(abs(s["L"] - s["S"]), 2.0, s)
        self.assertLess(abs(s["O"] - s["S"]), 2.0, s)

    def test_contas_da_tela_batem_com_a_grade(self):
        import numpy as np
        p = self._projeto()
        r = p.compor("a0", "5.8 GHz", ["ERM-01", "ERB-01"])
        comp = p._comp["a0"]; v = p.vista("a0")
        dentro = v.grade.dentro; val = comp["val"]
        req = p.prm["requisito_dbm"]
        acima = dentro & np.isfinite(val) & (val > req)
        self.assertAlmostEqual(r["estat"]["pct_acima"], round(100 * acima.sum() / dentro.sum(), 1))
        self.assertAlmostEqual(sum(r["estat"]["melhor_servidor_pct"].values()),
                               r["estat"]["pct_acima"], delta=0.3)
        # O que a leitura sob o cursor diz é o mesmo pixel da grade.
        x, y = self._px(p, v, 0, -200)
        lido = p.valor_em("a0", x + 0.5, y + 0.5)
        self.assertAlmostEqual(lido["dbm"], round(float(val[y, x]), 1))
        self.assertEqual(lido["servidor"], comp["nomes"][int(comp["idx"][y, x])])
        self.assertEqual(lido["fortes"][0]["nome"], lido["servidor"])
        self.assertAlmostEqual(lido["fortes"][0]["dbm"], lido["dbm"], delta=0.15)
        self.assertAlmostEqual(lido["fortes"][0]["dist_m"], 200, delta=3)

    def test_potencia_e_cabo_somam_sem_refazer_o_perfil(self):
        import numpy as np
        p = self._projeto()
        p.compor("a0", "5.8 GHz", ["ERM-01"]); antes = p._comp["a0"]["val"].copy()
        calc = p.calc["ERM-01"]
        self.assertEqual(p.atualizar_tx("ERM-01", {"wlan": {"5.8 GHz": {"potencia_dbm": 27}}}), "soma")
        self.assertEqual(p.atualizar_tx("ERM-01", {"perda_cabo_db": 2}), "soma")
        self.assertIs(p.calc["ERM-01"], calc)
        p.compor("a0", "5.8 GHz", ["ERM-01"]); depois = p._comp["a0"]["val"]
        ok = np.isfinite(antes)
        np.testing.assert_allclose(depois[ok] - antes[ok], 3.0 - 1.0, atol=1e-3)
        self.assertEqual(p.atualizar_tx("ERM-01", {"altura_m": 12}), "perfil")
        self.assertIsNot(p.calc["ERM-01"], calc)
        self.assertEqual(p.atualizar_tx("ERM-01", {"wlan": {"5.8 GHz": {"abertura_vertical": 30}}}),
                         "diagrama")

    def test_calibracao_acha_o_desvio_conhecido(self):
        import numpy as np
        p = self._projeto()
        rng = np.random.default_rng(2)
        med = []
        for nome in ("ERM-01", "ERB-01"):
            c = p.calc[nome]
            ang = rng.uniform(0, 2 * np.pi, 120); dist = rng.uniform(40, 400, 120)
            xs, ys = c.xy[0] + dist * np.cos(ang), c.xy[1] + dist * np.sin(ang)
            ab_v, incl, setor = p._params_antena(nome, "5.8 GHz")
            est = p.base_db(nome, "5.8 GHz") - p._perda_nos_pontos(c, "5.8 GHz", xs, ys, ab_v, incl, setor)
            for x, y, e in zip(xs, ys, est):
                if np.isfinite(e) and e > -95:
                    la, lo = _latlon_utm(x, y)
                    med.append((nome, "5.8 GHz", x, y, float(e) + 5.0 + rng.normal(0, 2), la, lo))
        p.medicoes = med
        p._calibrar()
        cal = p.resumo_calibracao()["5.8 GHz"]
        self.assertTrue(cal["calibrado"])
        self.assertAlmostEqual(cal["correcao_db"], 5.0, delta=0.6)
        self.assertAlmostEqual(cal["rms_db"], 2.0, delta=0.6)
        p.compor("a0", "5.8 GHz", ["ERM-01", "ERB-01"])
        erro = p.medicoes_na_vista("a0")["erro"]
        self.assertAlmostEqual(erro["vies_db"], 0.0, delta=0.6)    # já corrigido
        p.usar_calibracao = False
        p.compor("a0", "5.8 GHz", ["ERM-01", "ERB-01"])
        self.assertAlmostEqual(p.medicoes_na_vista("a0")["erro"]["vies_db"], -5.0, delta=0.6)

    def test_proposta_copia_a_erm_da_planilha_e_sai_na_planilha(self):
        p = self._projeto()
        la, lo = _latlon_utm(self.ox + 200, self.oy - 250)
        nome = p.nova_proposta(la, lo)
        t = p.txs[nome]
        self.assertEqual(nome, "PROPOSTA-01")
        self.assertEqual((t["altura_m"], t["wlan"]["5.8 GHz"]["ganho_dbi"],
                          t["wlan"]["2.4 GHz"]["abertura_vertical"]), (6.0, 7.0, 25.0))
        self.assertIn(nome, p.calc)
        p.atualizar_tx("ERM-01", {"altura_m": 9.5, "wlan": {"2.4 GHz": {"ativa": False}}})
        saida = self.tmp / "salva.csv"
        p.salvar_planilha(saida)
        txt = saida.read_text(encoding="utf-8-sig")
        self.assertIn("mastro novo", txt)                     # a coluna a mais fica
        q = self.cp.Projeto(self.tmp)
        q.planilha = str(saida); q.mos = p.mos
        q.carregar_planilha()
        self.assertEqual(q.txs["ERM-01"]["altura_m"], 9.5)
        self.assertFalse(q.txs["ERM-01"]["wlan"]["2.4 GHz"]["ativa"])
        self.assertTrue(q.txs["ERM-01"]["wlan"]["5.8 GHz"]["ativa"])
        self.assertTrue(q.txs[nome]["proposta"])
        self.assertAlmostEqual(q.txs[nome]["lat"], la, places=6)
        self.assertTrue(p.remover_tx(nome)); self.assertNotIn(nome, p.calc)
        self.assertFalse(p.remover_tx("ERM-01"))              # só proposta sai

    def test_reabrir_le_o_calculo_do_disco(self):
        self._projeto()
        import cobertura_estimada as ce
        with mock.patch.object(ce, "_geometria", side_effect=AssertionError("recalculou")):
            q = self._projeto()
        self.assertEqual(set(q.calc), {"ERM-01", "ERB-01"})
        # k = 4/3 gravado e relido sem perder casas: a chave não muda.
        self.assertEqual(q.prm["k"], 4.0 / 3.0)

    def test_servidor_local(self):
        import json as _j
        from urllib.request import urlopen, Request
        from urllib.error import HTTPError
        import cobertura_servidor as cs
        p = self._projeto()
        srv = cs.Servidor(p, dialogos=False)
        srv.iniciar(); self.addCleanup(srv.parar)
        self.assertEqual(srv.httpd.server_address[0], "127.0.0.1")   # só esta máquina

        def get(rota):
            with urlopen(srv.url + rota.lstrip("/"), timeout=10) as r:
                return r.read(), r.headers.get("Content-Type")

        def post(rota, corpo):
            rq = Request(srv.url + rota.lstrip("/"), _j.dumps(corpo).encode(),
                         {"Content-Type": "application/json"})
            with urlopen(rq, timeout=30) as r:
                return _j.loads(r.read())
        est = _j.loads(get("/api/estado")[0])
        self.assertTrue(est["carregado"])
        self.assertEqual([t["nome"] for t in est["txs"]], ["ERM-01", "ERB-01"])
        r = post("/api/compor", {"id": "a0", "banda": "5.8 GHz", "nomes": ["ERM-01"]})
        png, tipo = get(f"/api/calor.png?id=a0&chave={r['chave']}&linha=1")
        self.assertEqual((png[:8], tipo), (b"\x89PNG\r\n\x1a\n", "image/png"))
        self.assertEqual(post("/api/tx", {"nome": "ERM-01", "campos": {"perda_cabo_db": 3}})["mudou"],
                         "soma")
        html, tipo = get("/")
        self.assertIn(b"Cobertura Estimada", html); self.assertIn("text/html", tipo)
        self.assertIn(b"api/compor", get("/static/app.js")[0])
        for rota in ("/static/../cobertura_projeto.py", "/static/%2e%2e/cobertura_projeto.py"):
            with self.assertRaises(HTTPError) as ctx:
                get(rota)
            self.assertEqual(ctx.exception.code, 404)

    def test_pagina_funciona_sem_internet_e_sem_texto_de_ia(self):
        import cobertura_servidor as cs
        web = cs.pasta_web()
        for n in ("index.html", "app.js", "app.css", "icone.svg"):
            txt = (web / n).read_text(encoding="utf-8")
            self.assertNotRegex(txt, r"https?://(?!www\.w3\.org/2000/svg)", n)
        html = (web / "index.html").read_text(encoding="utf-8")
        for proibido in ("Claude", "IA ", "inteligência artificial", "assistente"):
            self.assertNotIn(proibido, html)

    def test_altura_padrao_e_a_do_tipo(self):
        # Sem altura na planilha: o rádio da ERM fica a 6 m e o da ERB a 8 m.
        p = self.cp.Projeto(self.tmp)
        self.assertEqual(p._editavel({"nome": "ERB-09"})["altura_m"], 8.0)
        self.assertEqual(p._editavel({"nome": "ERM-31 PTP"})["altura_m"], 6.0)
        self.assertEqual(p._editavel({"nome": "ERB-09", "altura_m": 12})["altura_m"], 12.0)

    def test_build_do_programa_de_cobertura(self):
        aqui = Path(__file__).resolve().parent
        spec = (aqui / "build" / "cobertura_estimada.spec").read_text(encoding="utf-8")
        fora = spec.split("excludes=")[1]
        self.assertIn('"cobertura_web"', spec)
        self.assertIn("../cobertura_app.py", spec)
        self.assertIn("console=False", spec)
        self.assertIn('"rajant_api"', fora)                   # não fala com rádio
        self.assertNotIn('"tkinter"', fora)                   # janelas de arquivo
        self.assertTrue((aqui / "build" / "cobertura.ico").is_file())
        bat = (aqui / "build" / "gerar_exe_cobertura.bat").read_bytes()
        self.assertIn(b"\r\n", bat)
        for trecho in (b"--verificar", b"laspy[lazrs]", b"build\\cobertura_estimada.spec",
                       b"instalar_cobertura.bat"):
            self.assertIn(trecho, bat)
        for n in ("gerar_exe_cobertura.bat", "instalar_cobertura.bat", "desinstalar_cobertura.bat"):
            (aqui / "build" / n).read_bytes().decode("ascii")    # cmd não tropeça em acento

    def test_verificar_grava_o_resultado_em_arquivo(self):
        import cobertura_app as ca
        alvo = self.tmp / "verificacao.txt"
        rc = ca.verificar(str(alvo))
        txt = alvo.read_text(encoding="utf-8")
        self.assertIn("Verificação do Cobertura Estimada", txt)
        self.assertIn("ok      página (cobertura_web)", txt)
        self.assertIn("ok      GeoTIFF e coordenadas", txt)
        self.assertEqual(rc, 1 if "PROBLEMAS" in txt else 0)

    def test_pasta_de_dados_fora_da_pasta_do_programa(self):
        import cobertura_app as ca
        self.assertEqual(ca.pasta_dados(["--dados", str(self.tmp)]), self.tmp.resolve())
        with mock.patch.object(ca.sys, "frozen", True, create=True), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.tmp)}):
            os.environ.pop("COBERTURA_DADOS", None)
            self.assertEqual(ca.pasta_dados([]), self.tmp / "CoberturaEstimada")

    def test_programa_de_cobertura_nunca_fala_com_radio(self):
        aqui = Path(__file__).resolve().parent
        for f in ("cobertura_estimada.py", "cobertura_projeto.py", "cobertura_servidor.py",
                  "cobertura_app.py"):
            src = (aqui / f).read_text(encoding="utf-8")
            for proibido in ("runTask", "Breadcrumb(", "rajant_api"):
                self.assertNotIn(proibido, src, f)


if __name__ == "__main__":
    unittest.main(verbosity=2)
