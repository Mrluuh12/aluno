"use strict";
// Cobertura Estimada — a página. Fala só com o servidor local.

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const BANDAS = ["2.4 GHz", "5.8 GHz"];
const fmt = (v, c = 1) => (v === null || v === undefined || Number.isNaN(v)) ? "—"
  : Number(v).toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c });
const fmtB = b => b.replace(".", ",");

const S = {
  estado: null, rev: -1, ocupadoAntes: false, carregado: false,
  vistaId: null, info: null, banda: "5.8 GHz",
  sel: {},                        // vista → Set de nomes
  filtro: "todos", busca: "",
  base: null, calor: null, chave: null, estat: null, corr: 0,
  opac: 0.85, linha: true, nomes: true, med: false, medicoes: null,
  v: { s: 1, x: 0, y: 0 }, ajustado: false,
  editando: null, abaBanda: "5.8 GHz", modoProposta: false,
  pedidoComp: 0, timerComp: null, timerTx: {},
};

// ══════════════════ servidor ══════════════════
async function api(rota, corpo) {
  const op = corpo === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo)
  };
  const r = await fetch(rota, op);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.erro || `erro ${r.status}`);
  return j;
}
function carregarImg(url) {
  return new Promise((ok, falha) => {
    const im = new Image();
    im.onload = () => ok(im); im.onerror = falha; im.src = url;
  });
}
function toast(msg, opc = {}) {
  const t = $("#toast");
  t.className = "toast" + (opc.erro ? " erro" : "");
  t.innerHTML = "";
  const s = document.createElement("span"); s.textContent = msg; t.appendChild(s);
  if (opc.acao) {
    const b = document.createElement("button"); b.textContent = opc.acao.rotulo;
    b.onclick = () => { opc.acao.fn(); t.hidden = true; }; t.appendChild(b);
  }
  t.hidden = false;
  clearTimeout(t._t); t._t = setTimeout(() => (t.hidden = true), opc.ms || 4200);
}

// ══════════════════ cor da régua ══════════════════
function corDe(v) {
  const a = S.estado?.escala?.ancoras || [];
  if (!a.length || v === null || v === undefined) return "rgb(150,150,150)";
  const h = c => [parseInt(c.slice(0, 2), 16), parseInt(c.slice(2, 4), 16), parseInt(c.slice(4, 6), 16)];
  if (v <= a[0][0]) return `rgb(${h(a[0][1])})`;
  for (let i = 1; i < a.length; i++) {
    if (v <= a[i][0]) {
      const t = (v - a[i - 1][0]) / (a[i][0] - a[i - 1][0]);
      const c0 = h(a[i - 1][1]), c1 = h(a[i][1]);
      return `rgb(${c0.map((x, k) => Math.round(x + (c1[k] - x) * t))})`;
    }
  }
  return `rgb(${h(a[a.length - 1][1])})`;
}
function desenharLegenda() {
  const e = S.estado?.escala; if (!e) return;
  const cv = $("#cv-leg"), g = cv.getContext("2d");
  for (let x = 0; x < cv.width; x++) {
    g.fillStyle = corDe(e.min + (e.max - e.min) * x / (cv.width - 1));
    g.fillRect(x, 0, 1, cv.height);
  }
  const req = S.estado.prm.requisito_dbm;
  const xr = (req - e.min) / (e.max - e.min) * cv.width;
  g.fillStyle = "#fff"; g.fillRect(xr - 1.5, 0, 3, cv.height);
  const m = $("#leg-marcas"); m.innerHTML = "";
  const marcas = [-100, -90, -80, -70, -60, -50].filter(v => Math.abs(v - req) > 3);
  for (const v of [...marcas, req]) {
    const s = document.createElement("span");
    s.textContent = fmt(v, 0); s.style.left = `${(v - e.min) / (e.max - e.min) * 100}%`;
    if (v === req) s.className = "req";
    m.appendChild(s);
  }
}

// ══════════════════ estado geral ══════════════════
async function ciclo() {
  try {
    const e = await api("/api/estado");
    const mudouRev = e.rev !== S.rev;
    S.estado = e; S.rev = e.rev;
    const ocupado = e.ocupado;
    mostrarProgresso(e);
    const nCalc = e.txs.filter(t => t.calculada).length;
    $("#status").textContent = ocupado || e.estado.fase === "erro" ? ""
      : (e.carregado ? `${nCalc} de ${e.txs.length} ERB/ERM calculadas` : "");
    if (e.estado.fase === "erro" && S._ultErro !== e.estado.mensagem) {
      S._ultErro = e.estado.mensagem; toast(e.estado.mensagem, { erro: true, ms: 9000 });
    }
    if (S.ocupadoAntes && !ocupado) {
      if (e.ultima_exportacao && S._exportando) {
        S._exportando = false;
        toast(`${e.ultima_exportacao.arquivos.length} arquivos gravados`,
          { acao: { rotulo: "Abrir pasta", fn: () => api("/api/abrir", { caminho: e.ultima_exportacao.pasta }) }, ms: 9000 });
      }
      await aposCalculo();
    } else if (!S.carregado && e.carregado && !ocupado) {
      await aposCalculo();
    }
    if (mudouRev) { renderArquivos(); renderAjustes(); renderLista(); }
    S.ocupadoAntes = ocupado;
    $("#vazio").hidden = !!(e.carregado || ocupado);
    setTimeout(ciclo, ocupado ? 500 : 2500);
  } catch (err) {
    setTimeout(ciclo, 3000);
  }
}
function mostrarProgresso(e) {
  const p = $("#progresso"), es = e.estado;
  const ativo = e.ocupado && ["carregando", "calculando", "exportando"].includes(es.fase);
  p.hidden = !ativo;
  if (!ativo) return;
  $("#prog-tit").textContent = { carregando: "Abrindo", calculando: "Calculando", exportando: "Exportando" }[es.fase];
  const barra = $(".barra", p);
  if (es.total) {
    barra.classList.remove("indet");
    $("#prog-barra").style.width = `${Math.round(100 * es.feito / es.total)}%`;
    $("#prog-sub").textContent = `${es.feito} de ${es.total}` + (es.mensagem ? ` · ${es.mensagem}` : "");
  } else {
    barra.classList.add("indet"); $("#prog-sub").textContent = es.mensagem || "";
  }
}
async function aposCalculo() {
  S.carregado = !!S.estado.carregado;
  if (!S.carregado) return;
  const vs = S.estado.vistas;
  const sel = $("#vista"); sel.innerHTML = "";
  for (const v of vs) { const o = document.createElement("option"); o.value = v.id; o.textContent = v.nome; sel.appendChild(o); }
  const alvo = vs.some(v => v.id === S.vistaId) ? S.vistaId : (vs.find(v => v.id !== "todas") || vs[0])?.id;
  if (alvo) { sel.value = alvo; await abrirVista(alvo, alvo !== S.vistaId); }
  desenharLegenda(); $("#legenda").hidden = false;
}

// ══════════════════ vista ══════════════════
async function abrirVista(id, ajustar = true) {
  S.vistaId = id;
  const info = await api(`/api/vista?id=${encodeURIComponent(id)}`);
  S.info = info;
  if (!S.sel[id]) S.sel[id] = new Set(info.nomes);
  else for (const n of [...S.sel[id]]) if (!info.nomes.includes(n)) S.sel[id].delete(n);
  S.base = await carregarImg(`/api/base.png?id=${encodeURIComponent(id)}&r=${S.rev}`);
  S.calor = null;
  if (ajustar || !S.ajustado) ajustarVista();
  renderLista(); desenhar();
  await compor(true);
}
function selecionados() {
  const s = S.sel[S.vistaId] || new Set();
  return (S.info?.nomes || []).filter(n => s.has(n));
}
function compor(ja = false) {
  clearTimeout(S.timerComp);
  return new Promise(ok => {
    S.timerComp = setTimeout(async () => { await comporAgora(); ok(); }, ja ? 0 : 120);
  });
}
async function comporAgora() {
  if (!S.vistaId) return;
  const meu = ++S.pedidoComp;
  try {
    const r = await api("/api/compor", { id: S.vistaId, banda: S.banda, nomes: selecionados() });
    if (meu !== S.pedidoComp) return;
    const im = await carregarImg(`/api/calor.png?id=${encodeURIComponent(S.vistaId)}&chave=${encodeURIComponent(r.chave)}&linha=${S.linha ? 1 : 0}`);
    if (meu !== S.pedidoComp) return;
    S.calor = im; S.chave = r.chave; S.estat = r.estat; S.corr = r.correcao_db;
    renderCartoes(); renderLista(); desenhar();
    if (S.med) await carregarMedicoes();
  } catch (e) { toast(e.message, { erro: true }); }
}
async function carregarMedicoes() {
  if (!S.vistaId) return;
  S.medicoes = await api(`/api/medicoes?id=${encodeURIComponent(S.vistaId)}`);
  renderCartoes(); desenhar();
}

// ══════════════════ cartões ══════════════════
function anel(p) {
  const r = 22, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, p || 0));
  return `<svg class="anel" viewBox="0 0 52 52"><circle cx="26" cy="26" r="${r}" fill="none" stroke="#E4E9F5" stroke-width="6"/>
    <circle cx="26" cy="26" r="${r}" fill="none" stroke="#1D3BD1" stroke-width="6" stroke-linecap="round"
    stroke-dasharray="${c * v / 100} ${c}" transform="rotate(-90 26 26)"/></svg>`;
}
function renderCartoes() {
  const e = S.estat, el = $("#cartoes");
  if (!e) { el.innerHTML = ""; return; }
  const req = fmt(e.requisito_dbm, 0);
  let h = `<div class="cartao grande">${anel(e.pct_acima)}<div><div class="rot">Acima de ${req} <span class="u">dBm</span></div>
      <div class="val">${fmt(e.pct_acima)}<small>%</small></div>
      <div class="sub">${fmt(e.km2_acima, 2)} de ${fmt(e.km2_area, 2)} km²</div></div></div>
    <div class="cartao"><div class="rot">Mediana</div><div class="val">${fmt(e.mediana_dbm)}<small>dBm</small></div>
      <div class="sub">10% abaixo de ${fmt(e.p10_dbm)}</div></div>
    <div class="cartao"><div class="rot">Sem sinal</div><div class="val">${fmt(e.pct_sem_sinal)}<small>%</small></div>
      <div class="sub">${e.n_tx} ERB/ERM · ${fmtB(S.banda)}</div></div>`;
  if (S.med && S.medicoes) {
    const er = S.medicoes.erro;
    h += `<div class="cartao"><div class="rot">Estimado − medido</div><div class="val">${er.n ? fmt(er.vies_db) : "—"}<small>dB</small></div>
      <div class="sub">${er.n} leituras</div></div>
      <div class="cartao"><div class="rot">Erro RMS</div><div class="val">${er.n ? fmt(er.rms_db) : "—"}<small>dB</small></div>
      <div class="sub">correção ${fmt(S.corr)} dB</div></div>`;
  }
  el.innerHTML = h;
}

// ══════════════════ lista de ERB/ERM ══════════════════
function passaFiltro(t) {
  const q = S.busca.trim().toLowerCase();
  if (q && !t.nome.toLowerCase().includes(q)) return false;
  if (S.filtro === "ERB" && t.tipo !== "ERB") return false;
  if (S.filtro === "ERM" && (t.tipo !== "ERM" || t.proposta)) return false;
  if (S.filtro === "proposta" && !t.proposta) return false;
  return true;
}
function txPorNome(n) { return (S.estado?.txs || []).find(t => t.nome === n); }
function renderLista() {
  const ul = $("#txs"); if (!S.estado) return;
  const naVista = new Set(S.info?.nomes || []);
  const sel = S.sel[S.vistaId] || new Set();
  const pct = S.estat?.melhor_servidor_pct || {};
  const itens = S.estado.txs.filter(passaFiltro).sort((a, b) => (naVista.has(b.nome) - naVista.has(a.nome)) || a.nome.localeCompare(b.nome, "pt-BR", { numeric: true }));
  ul.innerHTML = "";
  for (const t of itens) {
    const li = document.createElement("li");
    const dentro = naVista.has(t.nome);
    li.className = "tx" + (sel.has(t.nome) && dentro ? " sel" : "") + (t.ativa ? "" : " off")
      + (dentro ? "" : " fora") + (S.editando === t.nome ? " ativo" : "");
    const wl = t.wlan[S.banda];
    const tp = t.proposta ? `<span class="tp PRO">PROP</span>` : `<span class="tp ${t.tipo}">${t.tipo}</span>`;
    const det = !t.calculada ? (t.lat === null ? "sem posição" : "sem terreno")
      : !wl.ativa ? `${fmtB(S.banda)} desligada`
      : `${fmt(t.altura_m, 0)} m · ${fmt(wl.potencia_dbm, 0)} dBm · ${fmt(wl.ganho_dbi, 0)} dBi`;
    li.innerHTML = `<span class="ck"></span><span class="nm">${tp}<span>${t.nome}</span></span>
      <span class="pct">${dentro && pct[t.nome] ? fmt(pct[t.nome]) + "%" : ""}</span><span class="det">${det}</span>`;
    li.querySelector(".ck").onclick = ev => { ev.stopPropagation(); if (dentro) alternar(t.nome); };
    li.onclick = () => abrirEditor(t.nome);
    ul.appendChild(li);
  }
  $("#cont-sel").textContent = `${selecionados().length}/${(S.info?.nomes || []).length}`;
}
function alternar(n) {
  const s = S.sel[S.vistaId]; if (!s) return;
  s.has(n) ? s.delete(n) : s.add(n);
  renderLista(); compor();
}

// ══════════════════ editor ══════════════════
function campoNum(rot, k, val, opc = {}) {
  const v = val === null || val === undefined ? "" : val;
  if (opc.faixa) {
    return `<div class="campo ${opc.largo ? "largo" : ""}"><label>${rot}</label><div class="deslizante">
      <input type="range" min="${opc.faixa[0]}" max="${opc.faixa[1]}" step="${opc.passo || 1}" value="${v}" data-k="${k}" data-par="r">
      <input type="number" step="${opc.passo || 1}" value="${v}" data-k="${k}" data-par="n"></div></div>`;
  }
  return `<div class="campo ${opc.largo ? "largo" : ""}"><label>${rot}</label>
    <input type="number" step="${opc.passo || "any"}" value="${v}" data-k="${k}" placeholder="${opc.vazio || ""}"></div>`;
}
function interruptor(rot, k, on) {
  return `<label class="interruptor"><input type="checkbox" data-k="${k}" ${on ? "checked" : ""}><span class="trilho"></span>${rot}</label>`;
}
function abrirEditor(nome) {
  S.editando = nome;
  const t = txPorNome(nome); if (!t) return;
  const ed = $("#editor"); ed.hidden = false;
  const wl = t.wlan[S.abaBanda];
  const selo = t.proposta ? `<span class="selo PRO">PROPOSTA</span>` : `<span class="selo ${t.tipo}">${t.tipo}</span>`;
  ed.innerHTML = `
    <div class="ed-topo"><span class="calc-ic" id="ed-calc"></span><h3 title="${t.nome}">${t.nome}</h3>${selo}
      <button class="fechar" id="ed-fechar">✕</button></div>
    <div class="ed-corpo">
      <div class="ed-grupo">${interruptor("Ativa", "ativa", t.ativa)}</div>
      <div class="ed-grupo"><h4>Posição</h4><div class="campos">
        ${campoNum("Latitude", "lat", t.lat === null ? null : +t.lat.toFixed(7), { passo: 0.000001 })}
        ${campoNum("Longitude", "lon", t.lon === null ? null : +t.lon.toFixed(7), { passo: 0.000001 })}
        ${campoNum("Altura da antena (m)", "altura_m", t.altura_m, { faixa: [1, 40], passo: 0.5, largo: true })}
        ${campoNum("Perda no cabo (dB)", "perda_cabo_db", t.perda_cabo_db, { passo: 0.5 })}
      </div><div class="nota" id="ed-cota">${t.cota_antena_m !== null ? `Antena a ${fmt(t.cota_antena_m)} m de altitude` : ""}</div></div>
      <div class="ed-grupo"><h4>Antena</h4><div class="campos">
        ${campoNum("Azimute (°)", "azimute", t.azimute, { passo: 1, vazio: "omni" })}
        ${campoNum("Abertura horizontal (°)", "abertura", t.abertura, { passo: 1, vazio: "omni" })}
        ${campoNum("Inclinação (°)", "inclinacao", t.inclinacao, { passo: 0.5 })}
      </div></div>
      <div class="ed-grupo"><h4>WLAN</h4>
        <div class="abas" id="ed-abas">${BANDAS.map(b => `<button data-b="${b}" class="${b === S.abaBanda ? "on" : ""}">${fmtB(b)}</button>`).join("")}</div>
        <div class="campos" data-banda="${S.abaBanda}">
          <div class="campo largo">${interruptor("Ligada", "w_ativa", wl.ativa)}</div>
          ${campoNum("Potência (dBm)", "w_potencia_dbm", wl.potencia_dbm, { faixa: [0, 33], passo: 0.5, largo: true })}
          ${campoNum("Ganho (dBi)", "w_ganho_dbi", wl.ganho_dbi, { passo: 0.5 })}
          ${campoNum("Abertura vertical (°)", "w_abertura_vertical", wl.abertura_vertical, { passo: 1, vazio: "sem" })}
        </div></div>
    </div>
    <div class="ed-rodape">
      <button class="btn" id="ed-so">Só esta</button>
      <button class="btn" id="ed-centrar">Centralizar</button>
      ${t.proposta ? `<button class="btn perigo" id="ed-remover">Remover</button>` : ""}
    </div>`;
  $("#ed-fechar").onclick = fecharEditor;
  $$("#ed-abas button").forEach(b => b.onclick = () => { S.abaBanda = b.dataset.b; abrirEditor(nome); });
  $("#ed-so").onclick = () => {
    const s = S.sel[S.vistaId]; if (!s) return;
    if (!(S.info.nomes || []).includes(nome)) { toast("Fora desta vista"); return; }
    s.clear(); s.add(nome); renderLista(); compor();
  };
  $("#ed-centrar").onclick = () => centrarEm(nome);
  const rm = $("#ed-remover");
  if (rm) rm.onclick = async () => { await api("/api/tx/remover", { nome }); fecharEditor(); await atualizarTudo(); };
  for (const inp of $$("input", ed)) {
    const ev = inp.type === "range" ? "input" : (inp.type === "checkbox" ? "change" : "input");
    inp.addEventListener(ev, () => {
      if (inp.dataset.par) {
        const par = inp.dataset.par === "r" ? "n" : "r";
        const outro = ed.querySelector(`input[data-k="${inp.dataset.k}"][data-par="${par}"]`);
        if (outro) outro.value = inp.value;
      }
      editar(nome, inp.dataset.k, inp.type === "checkbox" ? inp.checked : inp.value);
    });
  }
  renderLista();
}
function fecharEditor() { S.editando = null; $("#editor").hidden = true; renderLista(); desenhar(); }
function editar(nome, k, val) {
  let campos;
  if (k.startsWith("w_")) campos = { wlan: { [S.abaBanda]: { [k.slice(2)]: val } } };
  else campos = { [k]: (val === "" && ["azimute", "abertura"].includes(k)) ? null : val };
  const t = txPorNome(nome);
  if (t) {     // a lista mostra já, sem esperar o servidor
    if (k.startsWith("w_")) t.wlan[S.abaBanda][k.slice(2)] = k === "w_ativa" ? val : Number(val);
    else t[k] = k === "ativa" ? val : (val === "" ? null : Number(val));
    renderLista();
  }
  const chave = nome + "|" + k;
  clearTimeout(S.timerTx[chave]);
  const geo = ["lat", "lon", "altura_m"].includes(k);
  S.timerTx[chave] = setTimeout(async () => {
    const ic = $("#ed-calc"); if (ic) ic.classList.add("ocupado");
    try {
      const r = await api("/api/tx", { nome, campos });
      if (r.mudou === "perfil") await atualizarTudo(false);
      else await compor(true);
    } catch (e) { toast(e.message, { erro: true }); }
    if (ic) ic.classList.remove("ocupado");
  }, geo ? 350 : 140);
}
async function atualizarTudo(reabrirEditor = true) {
  S.estado = await api("/api/estado"); S.rev = S.estado.rev;
  if (S.vistaId) {
    S.info = await api(`/api/vista?id=${encodeURIComponent(S.vistaId)}`);
    const s = S.sel[S.vistaId];
    for (const n of S.info.nomes) if (!S._conhecidos?.has(n)) s.add(n);
    S._conhecidos = new Set(S.info.nomes);
  }
  if (reabrirEditor && S.editando && txPorNome(S.editando)) abrirEditor(S.editando);
  else if (S.editando && txPorNome(S.editando)) {
    const t = txPorNome(S.editando), el = $("#ed-cota");
    if (el && t.cota_antena_m !== null) el.textContent = `Antena a ${fmt(t.cota_antena_m)} m de altitude`;
  }
  renderLista(); await compor(true);
}

// ══════════════════ mapa ══════════════════
const cv = $("#cv"), g = cv.getContext("2d");
function tamanho() {
  const r = cv.getBoundingClientRect(), d = window.devicePixelRatio || 1;
  if (cv.width !== Math.round(r.width * d) || cv.height !== Math.round(r.height * d)) {
    cv.width = Math.round(r.width * d); cv.height = Math.round(r.height * d);
  }
  return { w: r.width, h: r.height, d };
}
function ajustarVista() {
  if (!S.info) return;
  const { w, h } = tamanho();
  const s = Math.min((w - 40) / S.info.largura, (h - 40) / S.info.altura);
  S.v = { s, x: (w - S.info.largura * s) / 2, y: (h - S.info.altura * s) / 2 };
  S.ajustado = true; desenhar();
}
function centrarEm(nome) {
  const m = (S.info?.txs || []).find(t => t.nome === nome); if (!m) return;
  const { w, h } = tamanho();
  S.v.s = Math.max(S.v.s, 1.2); S.v.x = w / 2 - m.x * S.v.s; S.v.y = h / 2 - m.y * S.v.s; desenhar();
}
function desenhar() {
  const { w, h, d } = tamanho();
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, cv.width, cv.height);
  if (!S.base) return;
  const { s, x, y } = S.v;
  g.setTransform(d * s, 0, 0, d * s, d * x, d * y);
  g.imageSmoothingEnabled = s < 2.5; g.imageSmoothingQuality = "high";
  g.drawImage(S.base, 0, 0);
  if (S.calor) { g.globalAlpha = S.opac; g.drawImage(S.calor, 0, 0); g.globalAlpha = 1; }
  g.setTransform(d, 0, 0, d, 0, 0);
  if (S.med && S.medicoes) {
    for (const p of S.medicoes.pontos) {
      const px = p.x * s + x, py = p.y * s + y;
      if (px < -10 || py < -10 || px > w + 10 || py > h + 10) continue;
      g.beginPath(); g.arc(px, py, 5, 0, 2 * Math.PI);
      g.fillStyle = corDe(p.medido); g.fill();
      g.lineWidth = 1.2; g.strokeStyle = "rgba(16,24,40,.8)"; g.stroke();
    }
  }
  const sel = S.sel[S.vistaId] || new Set();
  g.font = "600 12px " + getComputedStyle(document.body).fontFamily;
  for (const t of S.info?.txs || []) {
    const px = t.x * s + x, py = t.y * s + y;
    if (px < -40 || py < -40 || px > w + 40 || py > h + 40) continue;
    const ativo = t.na_vista && sel.has(t.nome) && t.ativa;
    const L = S.editando === t.nome ? 11 : 8.5;
    g.beginPath(); g.moveTo(px, py - L); g.lineTo(px - L, py + L * .8); g.lineTo(px + L, py + L * .8); g.closePath();
    g.fillStyle = ativo ? "#F5C518" : "#A3ACBA"; g.fill();
    g.lineWidth = S.editando === t.nome ? 2.6 : 1.6;
    g.setLineDash(t.proposta ? [3, 2] : []);
    g.strokeStyle = t.proposta ? "#fff" : "#111827"; g.stroke(); g.setLineDash([]);
    if (S.nomes && (ativo || S.editando === t.nome)) {
      g.lineWidth = 3.5; g.strokeStyle = "rgba(255,255,255,.92)"; g.lineJoin = "round";
      g.strokeText(t.nome, px + L + 4, py + 4); g.fillStyle = "#111827"; g.fillText(t.nome, px + L + 4, py + 4);
    }
  }
  if (S.vistaId === "todas") {
    g.font = "700 12px " + getComputedStyle(document.body).fontFamily;
    for (const a of S.info?.areas || []) {
      const px = a.x * s + x, py = a.y * s + y, tw = g.measureText(a.nome).width + 18;
      g.fillStyle = "rgba(3,23,149,.86)"; arred(px - tw / 2, py - 12, tw, 24, 12); g.fill();
      g.fillStyle = "#fff"; g.fillText(a.nome, px - tw / 2 + 9, py + 4);
      a._caixa = [px - tw / 2, py - 12, tw, 24];
    }
  }
}
function arred(x, y, w, h, r) {
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}
function paraImagem(ev) {
  const r = cv.getBoundingClientRect();
  const mx = ev.clientX - r.left, my = ev.clientY - r.top;
  return { mx, my, ix: (mx - S.v.x) / S.v.s, iy: (my - S.v.y) / S.v.s };
}
function marcadorEm(mx, my) {
  let melhor = null, dmin = 14;
  for (const t of S.info?.txs || []) {
    const d = Math.hypot(t.x * S.v.s + S.v.x - mx, t.y * S.v.s + S.v.y - my);
    if (d < dmin) { dmin = d; melhor = t; }
  }
  return melhor;
}
function areaEm(mx, my) {
  if (S.vistaId !== "todas") return null;
  return (S.info?.areas || []).find(a => a._caixa && mx >= a._caixa[0] && mx <= a._caixa[0] + a._caixa[2]
    && my >= a._caixa[1] && my <= a._caixa[1] + a._caixa[3]);
}
let arraste = null, timerLeitura = null, ultLeitura = 0;
cv.addEventListener("mousedown", ev => { arraste = { x: ev.clientX, y: ev.clientY, vx: S.v.x, vy: S.v.y, moveu: false }; });
window.addEventListener("mouseup", ev => {
  if (!arraste) return;
  const foi = arraste.moveu; arraste = null; cv.classList.remove("arrastando");
  if (!foi) clique(ev);
});
window.addEventListener("mousemove", ev => {
  if (arraste) {
    const dx = ev.clientX - arraste.x, dy = ev.clientY - arraste.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) { arraste.moveu = true; cv.classList.add("arrastando"); $("#leitura").hidden = true; }
    if (arraste.moveu) { S.v.x = arraste.vx + dx; S.v.y = arraste.vy + dy; desenhar(); }
    return;
  }
  if (ev.target !== cv) return;
  pairar(ev);
});
cv.addEventListener("mouseleave", () => { $("#leitura").hidden = true; });
cv.addEventListener("wheel", ev => {
  ev.preventDefault();
  const { mx, my } = paraImagem(ev);
  const f = Math.pow(1.0018, -ev.deltaY);
  const s2 = Math.min(40, Math.max(0.05, S.v.s * f));
  S.v.x = mx - (mx - S.v.x) * s2 / S.v.s; S.v.y = my - (my - S.v.y) * s2 / S.v.s; S.v.s = s2;
  desenhar();
}, { passive: false });
cv.addEventListener("dblclick", ev => {
  const { mx, my } = paraImagem(ev); const s2 = Math.min(40, S.v.s * 2);
  S.v.x = mx - (mx - S.v.x) * 2; S.v.y = my - (my - S.v.y) * 2; S.v.s = s2; desenhar();
});
async function clique(ev) {
  if (ev.target !== cv) return;
  const { mx, my, ix, iy } = paraImagem(ev);
  if (S.modoProposta) {
    sairModo();
    try {
      const r = await api("/api/tx/nova", { id: S.vistaId, x: ix, y: iy, base: S.editando });
      await atualizarTudo(false);
      const s = S.sel[S.vistaId]; if (s && S.info.nomes.includes(r.nome)) s.add(r.nome);
      abrirEditor(r.nome); await compor(true);
    } catch (e) { toast(e.message, { erro: true }); }
    return;
  }
  const a = areaEm(mx, my);
  if (a) { $("#vista").value = a.id; await abrirVista(a.id); return; }
  const m = marcadorEm(mx, my);
  if (m) abrirEditor(m.nome);
}
function pairar(ev) {
  const { mx, my, ix, iy } = paraImagem(ev);
  const box = $("#leitura");
  const m = marcadorEm(mx, my);
  const ponto = S.med && S.medicoes ? S.medicoes.pontos.find(p => Math.hypot(p.x * S.v.s + S.v.x - mx, p.y * S.v.s + S.v.y - my) < 6) : null;
  posicionar(box, mx, my);
  if (m) {
    const t = txPorNome(m.nome) || {};
    const wl = t.wlan ? t.wlan[S.banda] : null;
    box.innerHTML = `<div class="dbm">${m.nome}</div><div class="srv">${t.proposta ? "proposta" : t.tipo || ""}</div>
      ${wl ? `<div class="pos">${fmt(t.altura_m, 1)} m · ${fmt(wl.potencia_dbm, 1)} dBm · ${fmt(wl.ganho_dbi, 1)} dBi</div>` : ""}`;
    box.hidden = false; return;
  }
  if (ponto) {
    box.innerHTML = `<div class="dbm">${fmt(ponto.medido)} <small>dBm medido</small></div>
      <div class="srv">${ponto.nome}</div><div class="pos">estimado ${fmt(ponto.estimado)} dBm</div>`;
    box.hidden = false; return;
  }
  if (!S.info || ix < 0 || iy < 0 || ix >= S.info.largura || iy >= S.info.altura) { box.hidden = true; return; }
  clearTimeout(timerLeitura);
  const agora = performance.now();
  timerLeitura = setTimeout(async () => {
    ultLeitura = performance.now();
    try {
      const v = await api(`/api/valor?id=${encodeURIComponent(S.vistaId)}&x=${ix.toFixed(1)}&y=${iy.toFixed(1)}`);
      if (!v || v.lat === undefined) { box.hidden = true; return; }
      const fortes = (v.fortes || []).map(f => `<span>${f.nome}</span><span>${fmt(f.dbm)}</span><span>${fmt(f.dist_m, 0)} m</span>`).join("");
      box.innerHTML = `<div class="dbm">${v.dbm === null ? "sem sinal" : fmt(v.dbm)} ${v.dbm === null ? "" : "<small>dBm</small>"}</div>
        ${v.servidor ? `<div class="srv">${v.servidor}</div>` : ""}
        ${fortes ? `<div class="fortes">${fortes}</div>` : ""}
        <div class="pos">${v.cota_m !== null ? fmt(v.cota_m) + " m · " : ""}${fmt(v.lat, 6)}, ${fmt(v.lon, 6)}</div>`;
      posicionar(box, mx, my); box.hidden = false;
    } catch (e) { box.hidden = true; }
  }, agora - ultLeitura > 60 ? 0 : 60);
}
function posicionar(box, mx, my) {
  const r = $("#mapa").getBoundingClientRect();
  const x = mx + 16 + 230 > r.width ? mx - 230 : mx + 16;
  const y = my + 16 + 150 > r.height ? my - 150 : my + 16;
  box.style.left = `${x}px`; box.style.top = `${y}px`;
}
function sairModo() { S.modoProposta = false; cv.classList.remove("mira"); $("#aviso-modo").hidden = true; $("#t-proposta").classList.remove("on"); }

// ══════════════════ gavetas ══════════════════
function abrirGaveta(id) { $("#fundo-gaveta").hidden = false; $(id).hidden = false; }
function fecharGavetas() { $("#fundo-gaveta").hidden = true; $$(".gaveta").forEach(g => (g.hidden = true)); }
function itemArq(a, onRm) {
  const li = document.createElement("li");
  const ext = (a.nome.split(".").pop() || "").toUpperCase();
  li.innerHTML = `<span class="ext">${ext}</span><span class="nm" title="${a.caminho}">${a.nome}</span><button class="rm" title="Remover">✕</button>`;
  li.querySelector(".rm").onclick = onRm;
  return li;
}
function renderArquivos() {
  const e = S.estado; if (!e) return;
  const rm = c => async () => { await api("/api/arquivos/remover", { caminho: c }); await ciclo1(); };
  const la = $("#l-areas"); la.innerHTML = "";
  if (!e.arquivos.length) la.innerHTML = `<li class="vazio-l">—</li>`;
  for (const a of e.arquivos) la.appendChild(itemArq(a, rm(a.caminho)));
  const lp = $("#l-planilha"); lp.innerHTML = "";
  if (e.planilha) lp.appendChild(itemArq({ nome: e.planilha.split(/[\\/]/).pop(), caminho: e.planilha }, rm(e.planilha)));
  else lp.innerHTML = `<li class="vazio-l">—</li>`;
  const lm = $("#l-medicoes"); lm.innerHTML = "";
  if (!e.medicoes.length) lm.innerHTML = `<li class="vazio-l">—</li>`;
  for (const a of e.medicoes) lm.appendChild(itemArq(a, rm(a.caminho)));
  $("#g-avisos").innerHTML = (e.avisos || []).filter(a => a && !a.startsWith("lendo")).map(a => `<div>${a}</div>`).join("");
  $("#b-calcular").disabled = !e.arquivos.length || e.ocupado;
}
async function ciclo1() { S.estado = await api("/api/estado"); S.rev = S.estado.rev; renderArquivos(); renderAjustes(); renderLista(); }
const AJUSTES = [
  ["altura_rx_m", "Antena do veículo (m)", 0.5], ["ganho_rx_dbi", "Ganho do veículo (dBi)", 0.5],
  ["requisito_dbm", "Requisito (dBm)", 1], ["raio_m", "Raio de cálculo (m)", 100],
  ["k", "Fator k da Terra", 0.01], ["raio_livre_mastro_m", "Zona livre do mastro (m)", 1],
  ["atenuacao_vertical_max_db", "Atenuação vertical máx. (dB)", 1],
];
function renderAjustes() {
  const e = S.estado; if (!e) return;
  const c = $("#ajustes-corpo");
  if (c.contains(document.activeElement)) return;
  let h = `<div class="g-sec"><h4>Cálculo</h4>${AJUSTES.map(([k, r, p]) =>
    `<div class="aj-linha"><label>${r}</label><input type="number" step="${p}" data-prm="${k}" value="${Number(e.prm[k].toFixed(4))}"></div>`).join("")}</div>`;
  h += `<div class="g-sec"><h4>Calibração</h4>${interruptor("Aplicar correção das medições", "usar_calibracao", e.usar_calibracao)}`;
  if (e.calibracao) {
    h += `<table class="tab-cal"><tr><th>Banda</th><th>Correção</th><th>Erro RMS</th><th>Leituras</th></tr>${BANDAS.map(b => {
      const x = e.calibracao[b] || {};
      const corr = x.rejeitada_db !== null && x.rejeitada_db !== undefined ? `rejeitada (${fmt(x.rejeitada_db)})` : (x.calibrado ? `${fmt(x.correcao_db)} dB` : "—");
      return `<tr><td>${fmtB(b)}</td><td>${corr}</td><td>${x.rms_db !== null && x.rms_db !== undefined ? fmt(x.rms_db) + " dB" : "—"}</td><td>${x.n || 0}</td></tr>`;
    }).join("")}</table>`;
  } else h += `<div class="nota">${e.n_medicoes ? "" : "Sem medições"}</div>`;
  h += `</div>`;
  c.innerHTML = h;
  for (const inp of $$("input[data-prm]", c)) {
    inp.addEventListener("change", async () => {
      try {
        const r = await api("/api/prm", { campos: { [inp.dataset.prm]: inp.value } });
        if (!r.refazer) { await ciclo1(); desenharLegenda(); await compor(true); }
      } catch (er) { toast(er.message, { erro: true }); }
    });
  }
  const ck = $("input[data-k=usar_calibracao]", c);
  if (ck) ck.addEventListener("change", async () => { await api("/api/prm", { campos: { usar_calibracao: ck.checked } }); await ciclo1(); await compor(true); });
}

// ══════════════════ ações ══════════════════
async function escolherArquivos() {
  try {
    const r = await api("/api/arquivos/escolher", {});
    if (!r.caminhos || !r.caminhos.length) return;
    await ciclo1();
    abrirGaveta("#g-arquivos");
  } catch (e) { toast(e.message, { erro: true }); }
}
async function calcular() {
  fecharGavetas();
  try { await api("/api/calcular", {}); S.ocupadoAntes = true; } catch (e) { toast(e.message, { erro: true }); }
}
async function exportar(acao) {
  $("#m-exportar").hidden = true;
  try {
    if (acao === "vista") {
      if (!S.chave) { toast("Nada na tela"); return; }
      const r = await api("/api/exportar", { tipo: "vista", id: S.vistaId });
      if (r.cancelado) return;
      toast(`${r.arquivos.length} arquivos gravados`, { acao: { rotulo: "Abrir pasta", fn: () => api("/api/abrir", { caminho: r.pasta }) }, ms: 9000 });
    } else if (acao === "relatorio") {
      const r = await api("/api/exportar", { tipo: "relatorio" });
      if (r.cancelado) return;
      S._exportando = true; S.ocupadoAntes = true;
    } else {
      const r = await api("/api/planilha/salvar", { como: acao === "planilha_como" });
      if (r.cancelado) return;
      toast(`Planilha salva: ${r.caminho.split(/[\\/]/).pop()}`, { acao: { rotulo: "Abrir", fn: () => api("/api/abrir", { caminho: r.caminho }) } });
      await ciclo1();
    }
  } catch (e) { toast(e.message, { erro: true }); }
}

// ══════════════════ ligações ══════════════════
function ligar() {
  $("#vista").onchange = ev => abrirVista(ev.target.value);
  $$("#seg-banda button").forEach(b => b.onclick = () => {
    S.banda = b.dataset.b; $$("#seg-banda button").forEach(x => x.classList.toggle("on", x === b));
    S.abaBanda = S.banda; if (S.editando) abrirEditor(S.editando);
    renderLista(); compor(true);
  });
  $("#b-arquivos").onclick = () => { renderArquivos(); abrirGaveta("#g-arquivos"); };
  $("#b-ajustes").onclick = () => { renderAjustes(); abrirGaveta("#g-ajustes"); };
  $("#b-vazio-arquivos").onclick = escolherArquivos;
  $("#b-adicionar").onclick = escolherArquivos;
  $("#b-calcular").onclick = calcular;
  $("#fundo-gaveta").onclick = fecharGavetas;
  $$("[data-fechar]").forEach(b => (b.onclick = fecharGavetas));
  $("#b-exportar").onclick = ev => { ev.stopPropagation(); $("#m-exportar").hidden = !$("#m-exportar").hidden; };
  document.addEventListener("click", () => ($("#m-exportar").hidden = true));
  $$("#m-exportar button").forEach(b => (b.onclick = () => exportar(b.dataset.acao)));
  // Com filtro ou busca, "Todas" fica só com as que a lista mostra.
  $("#b-todas").onclick = () => {
    if (!S.info) return;
    S.sel[S.vistaId] = new Set(S.info.nomes.filter(n => { const t = txPorNome(n); return t && passaFiltro(t); }));
    renderLista(); compor();
  };
  $("#b-nenhuma").onclick = () => { if (!S.info) return; S.sel[S.vistaId] = new Set(); renderLista(); compor(); };
  $("#busca").oninput = ev => { S.busca = ev.target.value; renderLista(); };
  $$("#filtros button").forEach(b => b.onclick = () => {
    S.filtro = b.dataset.f; $$("#filtros button").forEach(x => x.classList.toggle("on", x === b)); renderLista();
  });
  $("#z-mais").onclick = () => zoom(1.4); $("#z-menos").onclick = () => zoom(1 / 1.4);
  $("#z-ajustar").onclick = ajustarVista;
  $("#t-linha").onclick = ev => { S.linha = !S.linha; ev.currentTarget.classList.toggle("on", S.linha); compor(true); };
  $("#t-nomes").onclick = ev => { S.nomes = !S.nomes; ev.currentTarget.classList.toggle("on", S.nomes); desenhar(); };
  $("#t-med").onclick = async ev => {
    S.med = !S.med; ev.currentTarget.classList.toggle("on", S.med);
    if (S.med) { if (!S.estado.n_medicoes) toast("Sem medições nos arquivos"); await carregarMedicoes(); }
    renderCartoes(); desenhar();
  };
  $("#t-proposta").onclick = ev => {
    S.modoProposta = !S.modoProposta; ev.currentTarget.classList.toggle("on", S.modoProposta);
    cv.classList.toggle("mira", S.modoProposta); $("#aviso-modo").hidden = !S.modoProposta;
  };
  $("#b-cancelar-modo").onclick = sairModo;
  $("#opac").oninput = ev => { S.opac = ev.target.value / 100; desenhar(); };
  window.addEventListener("resize", () => desenhar());
  window.addEventListener("keydown", ev => {
    if (ev.target.matches("input, select")) return;
    if (ev.key === "Escape") { sairModo(); fecharGavetas(); if (S.editando) fecharEditor(); }
    if (ev.key === "f" || ev.key === "F") ajustarVista();
  });
}
function zoom(f) {
  const { w, h } = tamanho(); const s2 = Math.min(40, Math.max(0.05, S.v.s * f));
  S.v.x = w / 2 - (w / 2 - S.v.x) * s2 / S.v.s; S.v.y = h / 2 - (h / 2 - S.v.y) * s2 / S.v.s; S.v.s = s2; desenhar();
}

ligar();
ciclo();
