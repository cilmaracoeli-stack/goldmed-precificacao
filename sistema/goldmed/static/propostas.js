(function () {
  const $ = (s) => document.querySelector(s);
  const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const R = (v) => v == null ? "—" : "R$ " + v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const N = (v, c = 2) => v == null ? "" : v.toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c });
  const Pc = (v, c = 2) => v == null ? "—" : (v * 100).toLocaleString("pt-BR", { minimumFractionDigits: 0, maximumFractionDigits: c }) + "%";
  const num = (s) => { const t = String(s ?? "").trim().replace(/\./g, "").replace(",", "."); const v = parseFloat(t); return isFinite(v) ? v : null; };
  const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
  function msg(t, tipo) { const el = $("#msg"); el.textContent = t; el.className = "msg " + tipo; clearTimeout(el._t); el._t = setTimeout(() => (el.className = "msg oculto"), 8000); }

  const comercial = document.body.dataset.perfil === "comercial";
  let st = novo(), res = null, skus = [], listaCli = [];
  function novo() { return { id: null, numero: null, tipo: "direta", modo: "cnpj", cnpj: null, itens: [{ codigo: "", qtd: 1 }] }; }

  // ---------- produtos ----------
  fetch("/api/skus").then((r) => r.json()).then((l) => {
    skus = l;
    $("#pListaSku").innerHTML = l.filter((p) => !p.sem_sku && !p.obsoleto).map((p) => `<option value="${esc(p.codigo)} · ${esc(p.descricao.slice(0, 90))}">`).join("");
  });
  const codDe = (txt) => String(txt || "").split("·")[0].trim();

  // ---------- tipo e cliente ----------
  function visivel() {
    document.querySelectorAll("#pTipos button").forEach((b) => b.classList.toggle("on", b.dataset.tipo === st.tipo));
    if (st.tipo !== "direta" && st.modo === "pf") st.modo = "cnpj";
    document.querySelectorAll("#pModos button").forEach((b) => b.classList.toggle("on", b.dataset.modo === st.modo));
    document.querySelectorAll(".so-direta").forEach((e) => (e.style.display = st.tipo === "direta" ? "" : "none"));
    document.querySelectorAll(".so-lic").forEach((e) => (e.style.display = st.tipo !== "direta" ? "" : "none"));
    document.querySelectorAll(".so-cnpj").forEach((e) => (e.style.display = st.modo === "cnpj" ? "" : "none"));
    document.querySelectorAll(".so-tipo").forEach((e) => (e.style.display = st.modo === "tipo" || (st.modo === "pf" && e.classList.contains("so-pf")) ? "" : "none"));
    if (st.tipo !== "direta") $("#pTipoCli").value = "licitacao";
    if (st.tipo === "licitacao_exon") $("#pUf").value = "MG";
    document.querySelectorAll(".so-exon-col").forEach((e) => (e.style.display = temExon() ? "" : "none"));
    $("#pNumero").textContent = st.numero ? `Proposta nº ${st.numero}` : "Proposta nova (ainda não salva)";
  }
  const temExon = () => !!(res && res.linhas.some((l) => l.exon));
  document.querySelectorAll("#pTipos button").forEach((b) => b.addEventListener("click", () => { st.tipo = b.dataset.tipo; visivel(); calc(); }));
  document.querySelectorAll("#pModos button").forEach((b) => b.addEventListener("click", () => { st.modo = b.dataset.modo; visivel(); calc(); }));
  const rot = (c) => `${c.cnpj_fmt} · ${c.razao_social} (${c.uf || "?"})`;
  async function buscaCli() {
    const q = $("#pCnpj").value.trim();
    const sel = listaCli.find((c) => rot(c) === q);
    if (sel) { st.cnpj = sel.cnpj; calc(); return; }
    if (q.length < 3) return;
    const d = await (await fetch("/api/clientes?limite=30&q=" + encodeURIComponent(q))).json();
    listaCli = d.itens; $("#pListaCli").innerHTML = listaCli.map((c) => `<option value="${esc(rot(c))}">`).join("");
  }
  $("#pCnpj").addEventListener("input", () => { clearTimeout(buscaCli._t); buscaCli._t = setTimeout(buscaCli, 250); });
  $("#pCnpj").addEventListener("change", buscaCli);
  ["#pTipoCli", "#pUf", "#pVend", "#pCapag"].forEach((s) => $(s).addEventListener("change", calc));
  $("#pProcesso").addEventListener("change", calc);

  // ---------- itens ----------
  function lerItens() {
    st.itens = [...document.querySelectorAll("#pItens tbody tr.it")].map((tr) => ({
      codigo: codDe(tr.querySelector(".i-sku").value), qtd: num(tr.querySelector(".i-qtd").value) || 0,
      descricao_edital: tr.querySelector(".i-ed").value, marca: tr.querySelector(".i-marca").value,
      preco: tr.querySelector(".i-preco").dataset.manual === "1" ? num(tr.querySelector(".i-preco").value) : null,
    }));
  }
  function corpo() {
    return { id: st.id, tipo: st.tipo, modo: st.modo, cnpj: st.modo === "cnpj" ? st.cnpj : null, uf: $("#pUf").value, tipo_cliente: $("#pTipoCli").value,
      vendedor: $("#pVend").value, vendedor_nome: comercial ? $("#pAutor").value.trim() : $("#pVendNome").value, capag: $("#pCapag").value, processo: $("#pProcesso").value, destinatario_texto: $("#pDestTexto").value,
      data: $("#pData").value, situacao: $("#pSit").value, itens: st.itens, pedido_fluxis: $("#pPedido").value.trim(), pedido_fluxis_data: $("#pPedidoData").value,
      condicoes: { pagamento: $("#cPag").value, entrega: $("#cEnt").value, validade: $("#cVal").value, observacoes: $("#cObs").value } };
  }
  async function calc() {
    clearTimeout(calc._t);
    calc._t = setTimeout(async () => {
      if (st.modo === "cnpj" && !st.cnpj) { $("#pContexto").innerHTML = '<p class="exp">Busque e escolha o CNPJ do cliente (ou use "Sem cadastro: tipo e UF").</p>'; res = null; desenhar(); return; }
      const r = await post("/api/propostas/calcular", corpo()); const d = await r.json();
      if (!r.ok) { msg(d.erro, "erro"); $("#pContexto").innerHTML = `<p class="alerta-txt">${esc(d.erro)}</p>`; return; }
      res = d; contexto(); desenhar();
      // cliente por CNPJ: sugere o vendedor do cadastro do Fluxis se o campo estiver vazio
      if (!comercial && !$("#pVendNome").value && d.cliente && d.cliente.vendedor_fluxis) { $("#pVendNome").value = d.cliente.vendedor_fluxis; $("#pVendNome").dispatchEvent(new Event("change")); }
      // distribuidor: condição de pagamento própria (prazo até 60 dias, parcela mínima), trocada só se o texto ainda for o padrão
      const pag = $("#cPag"), dist = d.frete && d.frete.distribuidor;
      if (dist && pag.value === PR.pag_padrao) pag.value = PR.pag_distribuidor;
      else if (!dist && pag.value === PR.pag_distribuidor) pag.value = PR.pag_padrao;
    }, 200);
  }
  function linhaHtml(i, e, l) {
    const err = l && l.erro;
    const prod = l && l.descricao ? `<small>${esc(l.descricao)}${l.anvisa ? ` · <span class="chip anvisa">ANVISA ${esc(l.anvisa)}</span>` : ""}${l.enquadramento && l.enquadramento !== "geral" ? ` · <span class="chip">${esc(l.enquadramento.replace("_", " ").toUpperCase())}</span>` : ""}</small>` : "";
    const manual = e.preco != null;
    const pv = l && !err ? (manual ? e.preco : l.preco) : e.preco;
    let h = `<tr class="it${l && l.abaixo_minimo ? " abaixo" : ""}${err ? " com-erro" : ""}"><td>${i + 1}</td>
      <td class="i-prod"><input class="i-sku" list="pListaSku" value="${esc(e.codigo)}" placeholder="SKU ou nome" autocomplete="off">${prod}
        <div class="i-extra"><textarea class="i-ed" rows="1" placeholder="Descrição do edital (opcional)">${esc(e.descricao_edital || "")}</textarea><input class="i-marca" value="${esc(e.marca || (l && l.marca) || "")}" placeholder="Marca" title="Marca"></div></td>
      <td class="num"><input class="i-qtd mini" value="${N(e.qtd, 0)}"></td><td>${esc((l && l.un) || "")}</td>
      <td class="num"><input class="i-preco mini${manual ? " manual" : ""}" data-manual="${manual ? 1 : 0}" value="${pv != null ? N(pv) : ""}" title="${l && !err ? `Tabela ${R(l.preco_tabela)} · mínimo ${R(l.preco_minimo)}` : ""}">
        ${l && !err ? `<br><small>tabela ${R(l.preco_tabela)}${manual ? ` · <a href="#" class="i-volta">voltar</a>` : ""}</small>` : ""}</td>`;
    if (err) return h + `<td colspan="9" class="sem">${esc(l.erro)}</td><td><button type="button" class="i-del sec" title="Tirar o item">✕</button></td></tr>`;
    if (!l) return h + `<td colspan="9"></td><td><button type="button" class="i-del sec">✕</button></td></tr>`;
    h += `<td class="num">${Pc(l.mc_aplicada, 1)}<br><small>(${Pc(l.mc_tabela, 1)})</small></td>
      <td class="num so-exon-col">${l.exon ? `${R(l.exon.com_icms)}<br><small>ICMS deson. ${R(l.exon.desonerado)}</small>` : "—"}</td>
      <td class="num">${Pc(l.icms_pct, 0)}<br><small>${R(l.icms_rs)}</small></td>
      <td class="num">${l.difal_pct ? `${Pc(l.difal_pct)}<br><small>${R(l.difal_rs)}</small>` : "—"}</td>
      <td class="num">${R(l.base_cbs)}</td>
      <td class="num" title="${esc(l.cbs_passos.map(([n, v]) => n + ": " + Pc(v)).join(" | "))}">${Pc(l.cbs_pct)}<br><small>${R(l.cbs_rs)}</small></td>
      <td class="num">${l.st_rs ? R(l.st_rs) : "—"}</td>
      <td class="num forte">${R(l.tot.total_un)}<br><small>${R(l.total_un)} / un</small></td>
      <td><button type="button" class="i-del sec" title="Tirar o item">✕</button></td></tr>`;
    if (l.motivo_bloqueio) h += `<tr class="abaixo motivo"><td></td><td colspan="14"><b>Por que está em vermelho:</b> ${esc(l.motivo_bloqueio)}</td></tr>`;
    return h;
  }
  function desenhar() {
    const tb = $("#pItens tbody");
    tb.innerHTML = st.itens.map((e, i) => linhaHtml(i, e, res && res.linhas[i])).join("");
    tb.querySelectorAll("tr.it").forEach((tr, i) => {
      tr.querySelector(".i-sku").addEventListener("change", (ev) => { const c = codDe(ev.target.value); ev.target.value = c; lerItens(); st.itens[i].preco = null; st.itens[i].marca = ""; calc(); });
      tr.querySelector(".i-qtd").addEventListener("change", () => { lerItens(); calc(); });
      tr.querySelector(".i-ed").addEventListener("change", lerItens);
      tr.querySelector(".i-marca").addEventListener("change", lerItens);
      const p = tr.querySelector(".i-preco");
      p.addEventListener("change", () => { p.dataset.manual = p.value.trim() ? "1" : "0"; lerItens(); calc(); });
      const v = tr.querySelector(".i-volta"); if (v) v.addEventListener("click", (ev) => { ev.preventDefault(); p.dataset.manual = "0"; lerItens(); calc(); });
      tr.querySelector(".i-del").addEventListener("click", () => { lerItens(); st.itens.splice(i, 1); if (!st.itens.length) st.itens.push({ codigo: "", qtd: 1 }); calc(); desenhar(); });
    });
    visivel(); totais(); travas();
  }
  function travas() {
    const b = !!(res && res.bloqueio);
    $("#pImprimir").classList.toggle("travado", b);
    $("#pImprimir").title = b ? "Bloqueado: há item com preço abaixo do mínimo (linha vermelha)" : "Abre a proposta no formato para o cliente. Use Imprimir › Salvar como PDF";
    [...$("#pSit").options].forEach((o) => { if (o.value !== "rascunho") o.disabled = b; });
    if (b && $("#pSit").value !== "rascunho") $("#pSit").value = "rascunho";
    $("#pSalvar").textContent = b ? "Salvar como rascunho" : "Salvar proposta";
  }
  $("#pAddItem").addEventListener("click", () => { lerItens(); st.itens.push({ codigo: "", qtd: 1 }); desenhar(); const ins = document.querySelectorAll("#pItens .i-sku"); ins[ins.length - 1].focus(); });
  $("#pColarLink").addEventListener("click", (e) => { e.preventDefault(); $("#pColarBox").classList.toggle("oculto"); });
  $("#pColarOk").addEventListener("click", () => {
    lerItens(); st.itens = st.itens.filter((x) => x.codigo);
    $("#pColar").value.split(/\r?\n/).map((l) => l.split(/[;\t]/)).forEach(([c, q]) => { if (c && c.trim()) st.itens.push({ codigo: c.trim(), qtd: num(q) || 1 }); });
    $("#pColar").value = ""; $("#pColarBox").classList.add("oculto"); calc(); desenhar();
  });

  function contexto() {
    const v = res.venda, c = res.cliente, aj = v.ajustes_perfil || {};
    let h = `<div class="tp-ctx"><div><span class="rot">Tipo</span><b>${esc(PR.tipos[st.tipo])}</b></div><div><span class="rot">Destino</span><b>${esc(v.uf)}</b></div>
      <div><span class="rot">Tipo de cliente</span><b>${esc(res.tipo_nome)}</b></div><div><span class="rot">Destinatário fiscal</span><b>${esc(res.perfil_nome)}${aj.exonerado ? " · ICMS exonerado" : ""}</b></div>
      <div><span class="rot">Frete da região</span><b>${Pc(res.frete_pct, 1)}</b></div>${res.frete && res.frete.distribuidor ? `<div><span class="rot">Frete (distribuidor)</span><b>${res.frete.modalidade === "CIF" ? "CIF · por conta da GoldMed" : "FOB · por conta do cliente"}</b><br><small>CIF acima de ${R(res.frete.limite)} em mercadoria sem CBS</small></div>` : `<div><span class="rot">Pedido mínimo</span><b>${R(res.pedido_minimo)}</b></div>`}</div>`;
    if (c) {
      h += `<p class="chips"><b>${esc(c.razao_social)}</b> <small>${esc(c.cnpj_fmt)} · ${esc(c.cidade || "")} ${esc(c.uf || "")}</small>
        ${c.redutor_gov ? '<span class="chip ok">Órgão público · redutor de compras governamentais</span>' : ""}
        ${c.cebas ? '<span class="chip ok">CEBAS vigente · CBS zero nos anexos</span>' : ""}
        ${c.orgao_estadual_mg ? '<span class="chip">Órgão estadual de MG</span>' : ""}
        <span class="chip">${c.contribuinte ? "Contribuinte do ICMS" : "Não contribuinte"}</span>
        <a class="chip link" href="/clientes?cnpj=${esc(c.cnpj)}">Abrir cadastro →</a></p>`;
    }
    if (res.bloqueio) h += `<div class="bloqueio">${esc(res.bloqueio)}</div>`;
    if (res.avisos.length) h += `<div class="alerta-cot"><b>Antes de enviar:</b><ul>${res.avisos.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></div>`;
    $("#pContexto").innerHTML = h;
  }
  function totais() {
    if (!res || !res.linhas.some((l) => !l.erro)) { $("#pTotais").innerHTML = '<p class="exp">Inclua itens para ver o cálculo do imposto e o total.</p>'; return; }
    const t = res.totais;
    const cx = (r, v, cls = "") => `<div class="${cls}"><span class="rot">${r}</span><b>${R(v)}</b></div>`;
    let h = res.bloqueio ? `<div class="bloqueio">${esc(res.bloqueio)}</div>` : "";
    h += `<h2 class="cab-sec">Cálculo do imposto <small class="sub">mesma ordem da nota fiscal do novo modelo</small></h2><div class="nf-quadro">`;
    h += cx("Base de cálculo do ICMS", res.linhas.filter((l) => !l.erro && (l.icms_pct || l.difal_pct)).reduce((s, l) => s + l.base_icms * l.qtd, 0)) + cx("Valor do ICMS", t.icms_rs) + cx("Valor do DIFAL (UF destino)", t.difal_rs);
    if (t.desonerado != null) h += cx("ICMS desonerado", t.desonerado);
    h += cx("ICMS-ST", t.st_rs) + cx("Base de cálculo IBS/CBS", t.base_cbs) + cx("Valor da CBS", t.cbs_rs) + cx("Valor do IBS", t.ibs_rs);
    h += (t.com_icms != null ? cx("Valor dos produtos com ICMS", t.com_icms) : "") + cx("Valor total dos produtos (sem CBS)", t.preco) + cx("Valor total da nota", t.total_un, "tot");
    h += `</div><p class="exp">Margem de contribuição da proposta: <b>${R(t.margem_rs)}</b> (${Pc(t.mc_pct, 1)} do valor dos produtos) · custo dos itens ${R(t.custo)}. O ICMS e o DIFAL já estão dentro do valor dos produtos; a CBS e a ST são somadas por fora.</p>`;
    $("#pTotais").innerHTML = h;
  }

  // ---------- salvar, abrir, imprimir ----------
  async function lista() {
    const l = await (await fetch("/api/propostas?q=" + encodeURIComponent($("#pBuscaProp").value))).json();
    $("#pListaN").textContent = `(${l.length})`;
    $("#pLista tbody").innerHTML = l.map((p) => `<tr><td>${esc(p.numero)}</td><td>${esc((p.criado_em || "").slice(0, 10).split("-").reverse().join("/"))}</td><td>${esc(PR.tipos[p.tipo] || p.tipo)}</td>
      <td>${esc(p.cliente)}</td><td class="num">${R(p.total)}</td><td><span class="chip${p.situacao === "ganha" ? " ok" : ""}">${esc({ rascunho: "Rascunho", enviada: "Enviada", ganha: "Ganha", perdida: "Perdida" }[p.situacao] || p.situacao)}</span></td>
      <td>${p.pedido_fluxis ? `<b>${esc(p.pedido_fluxis)}</b>` : "—"}</td><td>${esc(p.vendedor_nome || "—")}</td><td>${esc(p.autor)}</td>
      <td><button type="button" class="sec" data-abrir="${p.id}">Abrir</button> <a class="botao sec" href="/propostas/${p.id}/imprimir" target="_blank">Imprimir</a></td></tr>`).join("") || '<tr><td colspan="10">Nenhuma proposta encontrada.</td></tr>';
    document.querySelectorAll("[data-abrir]").forEach((b) => b.addEventListener("click", () => abrir(b.dataset.abrir)));
  }
  async function abrir(id) {
    const d = await (await fetch("/api/propostas/" + id)).json();
    st = { id: d.id, numero: d.numero, tipo: d.tipo, modo: d.modo || (d.cnpj ? "cnpj" : "tipo"), cnpj: d.cnpj, itens: d.itens || [] };
    $("#pUf").value = d.uf || "MG"; $("#pTipoCli").value = d.tipo_cliente || "hospital"; $("#pVend").value = d.vendedor || $("#pVend").value;
    if (!comercial) $("#pVendNome").value = d.vendedor_nome || "";
    $("#pCapag").value = d.capag || "A"; $("#pProcesso").value = d.processo || ""; $("#pDestTexto").value = d.destinatario_texto || ""; $("#pData").value = d.data || "";
    $("#pSit").value = d.situacao || "rascunho"; $("#pPedido").value = d.pedido_fluxis || ""; $("#pPedidoData").value = d.pedido_fluxis_data || ""; ganha();
    const c = d.condicoes || {}; $("#cPag").value = c.pagamento || ""; $("#cEnt").value = c.entrega || ""; $("#cVal").value = c.validade || ""; $("#cObs").value = c.observacoes || "";
    $("#pCnpj").value = d.calculo && d.calculo.cliente ? rot(d.calculo.cliente) : "";
    $("#pListaBox").open = false; msg(`Proposta ${d.numero} aberta.`, "ok"); calc(); desenhar(); window.scrollTo(0, 0);
  }
  $("#pSalvar").addEventListener("click", async () => {
    lerItens();
    const r = await post("/api/propostas", { proposta: corpo(), autor: $("#pAutor").value }); const d = await r.json();
    if (!r.ok) { msg(d.erro, "erro"); return; }
    st.id = d.id; st.numero = d.numero; localStorage.setItem("gm_autor", $("#pAutor").value); visivel(); lista();
    msg(res && res.bloqueio ? `Proposta ${d.numero} salva como rascunho. Ela só pode ser impressa depois que todos os preços estiverem no mínimo ou acima.` : `Proposta ${d.numero} salva. Use "Imprimir / PDF" para gerar o documento do cliente.`, res && res.bloqueio ? "erro" : "ok");
  });
  $("#pImprimir").addEventListener("click", () => { if (res && res.bloqueio) { msg(res.bloqueio, "erro"); window.scrollTo({ top: $("#pItens").getBoundingClientRect().top + window.scrollY - 80, behavior: "smooth" }); return; } if (!st.id) { msg("Salve a proposta antes de imprimir: o documento usa a versão salva.", "erro"); return; } window.open(`/propostas/${st.id}/imprimir`, "_blank"); });
  $("#pNova").addEventListener("click", () => { st = novo(); $("#pCnpj").value = ""; $("#pPedido").value = ""; $("#pPedidoData").value = ""; $("#pSit").value = "rascunho"; ganha(); $("#pProcesso").value = ""; $("#pDestTexto").value = ""; res = null; hoje(); visivel(); desenhar(); calc(); });
  $("#pEmpSalvar").addEventListener("click", async () => {
    const b = {}; document.querySelectorAll("[data-emp]").forEach((i) => (b[i.dataset.emp] = i.value));
    const r = await post("/api/empresa-proposta", b); msg(r.ok ? "Dados da empresa salvos: valem para todas as propostas." : "Não foi possível salvar.", r.ok ? "ok" : "erro");
  });
  $("#pCsv").addEventListener("click", () => {
    if (!res) return;
    const n = (v) => v == null ? "" : String(Math.round(v * 10000) / 10000).replace(".", ",");
    const cab = ["Item", "SKU", "Produto", "Descrição do edital", "Marca", "ANVISA", "Qtd", "Un", "Preço unit. sem CBS", "Valor com ICMS (exonerado)", "ICMS desonerado", "ICMS %", "ICMS R$/un", "DIFAL %", "DIFAL R$/un", "Base CBS/un", "CBS %", "CBS R$/un", "ST R$/un", "Total unit.", "Total da linha", "Margem %"];
    const rows = res.linhas.map((l, i) => l.erro ? [i + 1, l.codigo, l.erro] : [i + 1, l.codigo, l.descricao, l.descricao_edital, l.marca, l.anvisa || "", n(l.qtd), l.un, n(l.preco), n(l.exon && l.exon.com_icms), n(l.exon && l.exon.desonerado), n(l.icms_pct * 100), n(l.icms_rs), n(l.difal_pct * 100), n(l.difal_rs), n(l.base_cbs), n(l.cbs_pct * 100), n(l.cbs_rs), n(l.st_rs), n(l.total_un), n(l.tot.total_un), n(l.mc_aplicada * 100)]);
    const csv = [[`Proposta GoldMed ${st.numero || "(não salva)"} · ${PR.tipos[st.tipo]}`], cab, ...rows].map((r) => r.map((x) => `"${String(x ?? "").replace(/"/g, '""')}"`).join(";")).join("\r\n");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" })); a.download = `proposta-${st.numero || "nova"}.csv`; a.click();
  });
  function ganha() { document.querySelectorAll(".so-ganha").forEach((e) => (e.style.display = $("#pSit").value === "ganha" || $("#pPedido").value ? "" : "none")); }
  $("#pSit").addEventListener("change", () => { ganha(); if ($("#pSit").value === "ganha" && !$("#pPedido").value) { msg("Para marcar como ganha, informe o número do pedido de venda do Fluxis.", "erro"); $("#pPedido").focus(); } });
  $("#pBuscaProp").addEventListener("input", () => { clearTimeout(lista._t); lista._t = setTimeout(lista, 250); });
  function hoje() { $("#pData").value = new Date().toISOString().slice(0, 10); }
  $("#pAutor").value = localStorage.getItem("gm_autor") || "";
  if (comercial) { const f = () => { $("#pVendNome").value = $("#pAutor").value; }; f(); $("#pAutor").addEventListener("input", f); }
  else $("#pVendNome").addEventListener("change", (e) => { const v = PR.vendedores.find((x) => x.nome.toLowerCase() === e.target.value.trim().toLowerCase()); if (v && v.perfil) $("#pVend").value = v.perfil; calc(); });
  hoje(); visivel(); desenhar(); lista(); ganha();
})();
