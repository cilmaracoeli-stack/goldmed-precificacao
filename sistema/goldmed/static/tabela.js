(function () {
  const $ = (s) => document.querySelector(s);
  const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const R = (v) => v == null ? "—" : "R$ " + v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const Pc = (v, c = 1) => v == null ? "—" : (v * 100).toLocaleString("pt-BR", { minimumFractionDigits: 0, maximumFractionDigits: c }) + "%";
  const TIPO_NOME = { rev_var: "Revenda varejista", rev_atac: "Revenda atacadista", clinica: "Clínica / Home Care", hospital: "Hospitalar", licitacao: "Licitação / órgão público" };
  let modo = "tipo", linhas = [], ctx = null, mostrar = 100, cnpjSel = null, lista = [];

  function msg(t, tipo) { const el = $("#msg"); el.textContent = t; el.className = "msg " + tipo; clearTimeout(el._t); el._t = setTimeout(() => (el.className = "msg oculto"), 7000); }
  function visModo() {
    document.querySelectorAll(".tp-modo button").forEach((b) => b.classList.toggle("on", b.dataset.modo === modo));
    document.querySelectorAll(".so-tipo").forEach((e) => (e.style.display = modo === "tipo" || (modo === "pf" && e.classList.contains("so-pf")) ? "" : "none"));
    document.querySelectorAll(".so-cnpj").forEach((e) => (e.style.display = modo === "cnpj" ? "" : "none"));
    document.querySelectorAll(".so-cnpj-col").forEach((e) => (e.style.display = modo === "cnpj" ? "" : "none"));
  }
  document.querySelectorAll(".tp-modo button").forEach((b) => b.addEventListener("click", () => { modo = b.dataset.modo; visModo(); carregar(); }));

  // busca de clientes
  async function buscaCli() {
    const q = $("#tpCnpj").value.trim();
    const sel = lista.find((c) => rot(c) === q);
    if (sel) { cnpjSel = sel.cnpj; carregar(); return; }
    if (q.length < 3) return;
    const r = await fetch("/api/clientes?limite=30&q=" + encodeURIComponent(q)); const d = await r.json();
    lista = d.itens; $("#tpListaCli").innerHTML = lista.map((c) => `<option value="${esc(rot(c))}">`).join("");
  }
  const rot = (c) => `${c.cnpj_fmt} · ${c.razao_social} (${c.uf || "?"})`;
  $("#tpCnpj").addEventListener("input", () => { clearTimeout(buscaCli._t); buscaCli._t = setTimeout(buscaCli, 250); });
  $("#tpCnpj").addEventListener("change", buscaCli);
  $("#tpNovoBtn").addEventListener("click", () => { $("#tpNovo").open = true; $("#ncCnpj").focus(); });
  $("#ncSalvar").addEventListener("click", async () => {
    const corpo = { cnpj: $("#ncCnpj").value, razao_social: $("#ncRazao").value, uf: $("#ncUf").value, tipo_cliente: $("#ncTipo").value, contribuinte: $("#ncContrib").checked, autor: $("#ncAutor").value };
    const r = await fetch("/api/clientes", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) }); const d = await r.json();
    if (!r.ok) { msg(d.erro, "erro"); return; }
    msg(`CNPJ ${d.cnpj_fmt} cadastrado. Confira regime, órgão público e CEBAS em Clientes e CNPJ.`, "ok");
    $("#tpNovo").open = false; modo = "cnpj"; visModo(); cnpjSel = d.cnpj; lista = [d]; $("#tpCnpj").value = rot(d); carregar();
  });

  ["#tpTipo", "#tpPerfil", "#tpUf", "#tpVend", "#tpCapag", "#tpCanal", "#tpLinha", "#tpVendidos"].forEach((s) => $(s).addEventListener("change", carregar));
  $("#tpBusca").addEventListener("input", () => { clearTimeout(carregar._t); carregar._t = setTimeout(carregar, 300); });
  $("#tpMais").addEventListener("click", () => { mostrar += 200; desenhar(); });

  async function carregar() {
    if (modo === "cnpj" && !cnpjSel) { $("#tpContexto").innerHTML = '<p class="exp">Busque e escolha um CNPJ para ver a tabela deste cliente.</p>'; $("#tpCorpo").innerHTML = ""; $("#tpTot").textContent = ""; return; }
    const corpo = { modo, tipo: $("#tpTipo").value, perfil: $("#tpPerfil").value, uf: $("#tpUf").value, cnpj: cnpjSel, vendedor: $("#tpVend").value, capag: $("#tpCapag").value,
      canal: $("#tpCanal").value, linha: $("#tpLinha").value, q: $("#tpBusca").value, so_vendidos: $("#tpVendidos").checked };
    $("#tpCorpo").innerHTML = '<tr><td colspan="11">Calculando…</td></tr>';
    const r = await fetch("/api/tabela", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) }); const d = await r.json();
    if (!r.ok) { msg(d.erro, "erro"); return; }
    linhas = d.linhas; ctx = d.contexto; mostrar = 100; contexto(); desenhar();
  }
  function contexto() {
    const v = ctx.venda, c = ctx.cliente, aj = v.ajustes_perfil || {};
    let h = `<div class="tp-ctx"><div><span class="rot">Destino</span><b>${esc(v.uf)}</b></div><div><span class="rot">Tipo de cliente</span><b>${esc(ctx.tipo_nome)}</b></div>
      <div><span class="rot">Destinatário</span><b>${esc(ctx.perfil_nome)}</b></div><div><span class="rot">Frete da região</span><b>${Pc(ctx.frete_pct)}</b></div>
      <div><span class="rot">Pedido mínimo</span><b>${R(ctx.pedido_minimo)}</b></div></div>`;
    if (c) {
      h += `<div class="tp-cli"><h3>${esc(c.razao_social)} <small>${esc(c.cnpj_fmt)} · ${esc(c.cidade || "")} ${esc(c.uf || "")}</small></h3><p class="chips">
        ${c.redutor_gov ? '<span class="chip ok">Órgão público · redutor de compras governamentais na CBS</span>' : c.orgao_publico === "conferir" ? '<span class="chip alerta-chip">Órgão público? conferir natureza jurídica</span>' : ""}
        ${c.cebas ? `<span class="chip ok" title="${esc(c.cebas_situacao || "")}">CEBAS vigente · CBS zero nos anexos</span>` : c.cebas_provavel && !c.cebas_conferido ? '<span class="chip alerta-chip">Possível CEBAS · conferir</span>' : c.cebas_conferido && c.cebas_situacao ? `<span class="chip" title="${esc(c.cebas_situacao)}">Sem CEBAS vigente</span>` : ""}
        ${c.isento_icms ? '<span class="chip">ICMS exonerado (MG)</span>' : ""}
        <span class="chip">${c.contribuinte ? "Contribuinte do ICMS" : "Não contribuinte (consumidor final)"}</span>
        <span class="chip${c.simples === "nao_verificado" || c.simples === "provavel" ? " alerta-chip" : ""}">${{ mei: "MEI (Simples)", sim: "Simples Nacional", sim_regular: "Simples · regime regular IBS/CBS", nao: "Regime normal", provavel: "Simples provável · conferir", nao_verificado: "Regime não conferido" }[c.simples] || ""}</span>
        <a class="chip link" href="/clientes?cnpj=${esc(c.cnpj)}">Abrir cadastro e conferências →</a></p>
        <p class="exp">${esc(c.simples_info)}</p></div>`;
    }
    if (aj.redutor_gov && !c) h += '<p class="exp">Licitação: órgão público com redutor de compras governamentais aplicado na CBS.</p>';
    if ((ctx.avisos || []).length) h += `<div class="alerta-cot"><b>Antes de enviar a cotação:</b><ul>${ctx.avisos.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></div>`;
    $("#tpContexto").innerHTML = h;
  }
  function desenhar() {
    let h = "", g = null;
    linhas.slice(0, mostrar).forEach((l) => {
      if (l.grupo !== g) { g = l.grupo; h += `<tr class="grupo"><td colspan="11">${esc(g || "Sem linha")}</td></tr>`; }
      const prod = `${esc(l.descricao)}${l.anvisa ? ` <span class="chip anvisa">ANVISA ${esc(l.anvisa)}</span>` : ""}${l.sem_sku ? ' <span class="chip semsku">sem SKU no Fluxis</span>' : ""}${l.codigo_fornecedor && !l.anvisa ? ` <span class="chip" title="Código no fornecedor">${esc(l.codigo_fornecedor)}</span>` : ""}`;
      const rz = l.media_2026 && l.preco ? l.preco / l.media_2026.media : null, foraUn = rz != null && (rz > 3 || rz < 1 / 3);
      const med = l.media_2026 ? `${R(l.media_2026.media)}${rz != null ? (foraUn ? ' <small class="un-dif" title="A diferença é grande demais: a venda de 2026 pode ter sido em outra unidade (caixa × unidade). Confira o cadastro do SKU no Fluxis.">unidade diferente?</small>' : ` <small class="${rz >= 1 ? "sobe" : "desce"}">(${rz >= 1 ? "+" : ""}${Pc(rz - 1)})</small>`) : ""}<br><small>${l.media_2026.notas} nota(s) · ${Math.round(l.media_2026.qtd).toLocaleString("pt-BR")} ${esc(l.un || "un")}</small>` : "—";
      const c = ctx.cliente, sim = c && (c.simples === "mei" || c.simples === "sim"), normal = c && (c.simples === "nao" || c.simples === "sim_regular");
      const ce = !c || l.erro ? "" : sim ? `${R(l.total)}<br><small>Simples: sem crédito de CBS</small>` : normal ? `${R(l.preco)}<br><small>${c.simples === "sim_regular" ? "Simples regime regular" : "regime normal"}: credita a CBS</small>` : `<small class="un-dif">conferir regime</small><br><small>${R(l.preco)} ou ${R(l.total)}</small>`;
      const mc = l.media_cliente ? `${R(l.media_cliente.media)}<br><small>última ${esc(l.media_cliente.ultima.split("-").reverse().join("/"))}</small>` : "—";
      if (l.erro) {
        h += `<tr><td>${esc(l.sem_sku ? "—" : l.codigo)}</td><td>${prod}</td><td colspan="6" class="sem">${esc(l.erro === "sem custo" ? "Sem custo de compra no cadastro: informe o FOB ou o valor da NF em Margem por SKU." : l.erro)}</td><td class="num">${med}</td><td class="num so-cnpj-col"></td><td class="num so-cnpj-col">${mc}</td></tr>`;
        return;
      }
      const ex = l.exon ? `<br><small>preço c/ ICMS ${R(l.exon.com_icms)}<br>desconto ICMS 18% ${R(l.exon.desonerado)}</small>` : "";
      h += `<tr><td>${l.sem_sku ? "—" : document.body.dataset.perfil === "comercial" ? esc(l.codigo) : `<a href="/margens-sku?sku=${encodeURIComponent(l.codigo)}" title="Abrir o cadastro e as margens deste produto">${esc(l.codigo)}</a>`}</td><td>${prod}</td><td class="num forte">${R(l.preco)}${ex}</td><td class="num">${Pc(l.cbs_pct, 2)}</td><td class="num">${R(l.cbs)}</td>
        <td class="num forte">${R(l.total)}${l.st ? `<br><small>inclui ST ${R(l.st)}</small>` : ""}</td><td class="num">${Pc(l.icms)}${l.difal ? ` + DIFAL ${Pc(l.difal, 2)}` : ""}</td>
        <td class="num">${R(l.minimo)}</td><td class="num">${med}</td><td class="num so-cnpj-col">${ce}</td><td class="num so-cnpj-col">${mc}</td></tr>`;
    });
    $("#tpCorpo").innerHTML = h || '<tr><td colspan="11">Nenhum produto com esses filtros.</td></tr>';
    visModo();
    const ok = linhas.filter((l) => !l.erro), comMed = ok.filter((l) => l.media_2026 && l.preco / l.media_2026.media <= 3 && l.preco / l.media_2026.media >= 1 / 3);
    const rs = comMed.map((l) => l.preco / l.media_2026.media - 1).sort((a, b) => a - b);
    const dif = rs.length ? (rs.length % 2 ? rs[(rs.length - 1) / 2] : (rs[rs.length / 2 - 1] + rs[rs.length / 2]) / 2) : null;
    $("#tpTot").textContent = `${Math.min(mostrar, linhas.length)} de ${linhas.length} itens na tela · ${ok.length} com preço · ${linhas.length - ok.length} sem custo` +
      (dif != null ? ` · ${comMed.length} vendidos em 2026 para este tipo (mesma unidade): preço novo sem CBS ${dif >= 0 ? "+" : ""}${Pc(dif)} contra o praticado (mediana)` : "");
    $("#tpMais").style.display = linhas.length > mostrar ? "" : "none";
  }
  $("#baixar").addEventListener("click", () => {
    if (!linhas.length) return;
    const n = (v) => v == null ? "" : String(Math.round(v * 10000) / 10000).replace(".", ",");
    const cab = ["SKU", "Produto", "ANVISA", "Linha", "Preço com ICMS (exonerado)", "Desconto ICMS (exonerado)", "Preço sem CBS", "CBS %", "Valor CBS", "Total com CBS", "ICMS %", "DIFAL %", "Preço mínimo", "Média 2026 (tipo)", "Média 2026 (cliente)"];
    const rows = linhas.map((l) => [l.sem_sku ? "" : l.codigo, l.descricao, l.anvisa || "", l.grupo || "", n(l.exon && l.exon.com_icms), n(l.exon && l.exon.desonerado), n(l.preco), n(l.cbs_pct != null ? l.cbs_pct * 100 : null), n(l.cbs), n(l.total), n(l.icms != null ? l.icms * 100 : null), n(l.difal ? l.difal * 100 : 0), n(l.minimo), n(l.media_2026 && l.media_2026.media), n(l.media_cliente && l.media_cliente.media)]);
    const titulo = ctx.cliente ? `${ctx.cliente.razao_social} ${ctx.cliente.cnpj_fmt}` : `${ctx.tipo_nome} ${ctx.venda.uf}`;
    const csv = [[`Tabela de preços GoldMed · ${titulo}`], cab, ...rows].map((r) => r.map((x) => `"${String(x).replace(/"/g, '""')}"`).join(";")).join("\r\n");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" }));
    a.download = `tabela-precos-${titulo.replace(/[^\w]+/g, "-").slice(0, 60)}.csv`; a.click();
  });
  const pre = new URLSearchParams(location.search).get("cnpj");
  if (pre) { modo = "cnpj"; cnpjSel = pre.replace(/\D/g, ""); fetch("/api/clientes/" + cnpjSel).then((r) => r.json()).then((c) => { if (c.cnpj) { lista = [c]; $("#tpCnpj").value = rot(c); } }); }
  visModo(); carregar();
})();
