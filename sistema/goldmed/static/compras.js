(function () {
  const $ = (s) => document.querySelector(s);
  const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const R = (v) => v == null ? "—" : "R$ " + Number(v).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const Pc = (v) => v == null ? "—" : (v * 100).toLocaleString("pt-BR", { maximumFractionDigits: 2 }) + "%";
  const diretoria = () => document.body.dataset.perfil !== "comercial" && document.body.dataset.perfil !== "fiscal";
  const NOMES = Object.fromEntries(CP.anexos.map((a, i) => [a, CP.anexos_nome[i]]));
  let itens = [], prev = null;
  function msg(t, tipo) { const el = $("#msg"); el.textContent = t; el.className = "msg " + tipo; clearTimeout(el._t); if (tipo !== "erro") el._t = setTimeout(() => (el.className = "msg oculto"), 9000); el.scrollIntoView({ block: "center", behavior: "smooth" }); }
  function marcaForn(falta) { $("#cForn").classList.toggle("campo-falta", falta); $("#cFornFalta").classList.toggle("oculto", !falta); }
  const fmtV = (k, v) => v == null || v === "" ? "—" : ["nf_valor", "ipi", "st"].includes(k) ? R(v) : k === "aliq_icms_compra" ? Pc(v) : k === "enquadramento" ? (NOMES[v] || v) : v === true ? "sim" : v === false ? "não" : esc(v);

  async function ler(corpo) {
    const r = await fetch("/api/compras/ler", { method: "POST", body: corpo }); const d = await r.json();
    if (!r.ok) { msg(d.erro, "erro"); return false; }
    itens = d.itens;
    if (d.fornecedor) $("#cForn").value = d.fornecedor;
    if (d.numero) $("#cNum").value = d.numero;
    if (d.validade) $("#cVal").value = d.validade;
    if (d.data) $("#cData").value = d.data;
    if (d.cnpj_fornecedor && !d.fornecedor) msg(`CNPJ do fornecedor no PDF (${d.cnpj_fornecedor}) não está no cadastro de fornecedores: escolha o fornecedor na lista.`, "erro");
    return true;
  }
  async function conferir() {
    $("#msg").className = "msg oculto";
    const cola = $("#cCola").value.trim();
    if (cola && cola !== conferir.ultima) { if (!(await ler(cola))) return; conferir.ultima = cola; }
    if (!itens.length) { msg("Cole as linhas da planilha do fornecedor ou envie o arquivo.", "erro"); return; }
    const r = await fetch("/api/compras/previa", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ fornecedor: $("#cForn").value, itens }) });
    const d = await r.json();
    if (!r.ok) { const falta = !$("#cForn").value.trim(); marcaForn(falta); msg(d.erro, "erro"); if (falta) $("#cForn").focus(); return; }
    marcaForn(false);
    if (d.fornecedor_inferido) { $("#cForn").value = d.fornecedor_inferido; msg(`Fornecedor preenchido pelo cadastro dos SKUs colados: ${d.fornecedor_inferido}. Confira antes de gravar.`, "ok"); }
    prev = d; desenhar();
  }
  const ROT = { novo: ["Novo", "ok"], atualiza: ["Atualiza", ""], igual: ["Sem mudança", ""], erro: ["Erro", "alerta-chip"] };
  function seta(a, b) { if (a == null || b == null) return ""; const v = b / a - 1; return Math.abs(v) < 0.0005 ? "" : ` <small class="${v > 0 ? "sobe" : "desce"}">(${v > 0 ? "+" : ""}${Pc(v)})</small>`; }
  function desenhar() {
    $("#cRes").classList.remove("oculto");
    const s = prev.resumo; $("#cResumo").textContent = `${s.novo} novo(s) · ${s.atualiza} atualiza(m) · ${s.igual} sem mudança · ${s.erro} com erro` + (s.divergencias ? ` · ${s.divergencias} com DIVERGÊNCIA de parametrização (vêm desmarcados)` : "");
    $("#cTab tbody").innerHTML = prev.linhas.map((l) => {
      const [rt, cl] = ROT[l.status];
      const mud = l.mudancas.length ? l.mudancas.map((m) => `<div><b>${esc(m.rotulo)}:</b> ${fmtV(m.campo, m.antes)} → <b>${fmtV(m.campo, m.depois)}</b></div>`).join("") : '<span class="exp">—</span>';
      const opts = ['<option value="">manter</option>', ...CP.anexos.map((a) => `<option value="${a}">${esc(NOMES[a])}</option>`)].join("");
      const trib = l.trib_validada ? `<span class="chip ok">validado</span> ${esc(l.enquadramento_texto)}` : `${l.entrada.cclass ? `<span class="chip alerta-chip">cClassTrib ${esc(l.entrada.cclass)} a conferir</span><br>` : ""}<select class="c-enq">${opts}</select><br><small>atual: ${esc(NOMES[l.enquadramento_atual] || "—")}</small>`;
      const ra = l.ref_antes || {}, rd = l.ref_depois || {};
      const divh = (l.divergencias || []).length ? `<div class="diverg"><b>Divergência cadastro × fornecedor:</b>${l.divergencias.map((x) => `<div>${esc(x.campo)}: cadastro <b>${esc(x.cadastro)}</b> · fornecedor <b>${esc(x.fornecedor)}</b></div>`).join("")}</div>` : "";
      const aviso = divh + [...l.erros.map((e) => `<div class="alerta-txt">${esc(e)}</div>`), ...l.avisos.map((a) => `<div><small>${esc(a)}</small></div>`)].join("");
      return `<tr data-n="${l.n}" class="${l.status === "erro" ? "bloq" : ""}"><td class="c"><input type="checkbox" class="c-ap" ${(l.status === "novo" || l.status === "atualiza") && !l.conferir ? "checked" : ""} ${l.status === "erro" ? "disabled" : ""}></td>
        <td>${l.n}</td><td><span class="chip ${cl}">${rt}</span>${l.como && l.status !== "novo" ? `<br><small>achado por ${esc(l.como)}</small>` : ""}</td>
        <td><input class="mini c-sku" value="${esc(l.sku)}" placeholder="SKU Fluxis" title="Troque para o SKU certo, se o sistema achou outro (ou não achou)">${l.status !== "novo" && l.sku ? `<br><a href="/margens-sku?sku=${encodeURIComponent(l.sku)}" target="_blank"><small>abrir cadastro</small></a>` : ""}</td>
        <td>${esc(l.descricao)}${l.status !== "novo" && l.entrada.descricao && l.entrada.descricao !== l.descricao ? `<br><small>no fornecedor: ${esc(l.entrada.codigo_fornecedor || "")} ${esc(l.entrada.descricao)} · ${esc(l.entrada.un || "")}</small>` : ""}${aviso}</td><td>${mud}</td><td>${trib}</td>
        <td class="num">${R(ra.hosp_mg)} → <b>${R(rd.hosp_mg)}</b>${seta(ra.hosp_mg, rd.hosp_mg)}</td><td class="num">${R(ra.dist_sp)} → <b>${R(rd.dist_sp)}</b>${seta(ra.dist_sp, rd.dist_sp)}</td></tr>`;
    }).join("");
    document.querySelectorAll("#cTab .c-sku").forEach((inp) => inp.addEventListener("change", () => {
      const tr = inp.closest("tr"), l = prev.linhas.find((x) => x.n === +tr.dataset.n);
      itens[l.n - 1].sku = inp.value.trim();
      conferir();
    }));
    $("#cGravar").disabled = !diretoria() || !prev.linhas.length;
    $("#cRes").scrollIntoView({ block: "start", behavior: "smooth" });
    $("#cBloq").classList.toggle("oculto", diretoria());
  }
  $("#cGravar").addEventListener("click", async () => {
    if (!$("#cAutor").value.trim()) { msg("Escreva seu nome antes de gravar.", "erro"); $("#cAutor").focus(); return; }
    const escolhas = [...document.querySelectorAll("#cTab tbody tr")].map((tr) => ({ n: +tr.dataset.n, aplicar: tr.querySelector(".c-ap").checked,
      sku: tr.querySelector(".c-sku") ? tr.querySelector(".c-sku").value.trim() : null, enquadramento: tr.querySelector(".c-enq") ? tr.querySelector(".c-enq").value : null }));
    if (!escolhas.some((e) => e.aplicar)) { msg("Nenhuma linha marcada para aplicar.", "erro"); return; }
    const cab = { fornecedor: $("#cForn").value, numero: $("#cNum").value, data: $("#cData").value, validade: $("#cVal").value, obs: $("#cNota").value, itens };
    const r = await fetch("/api/compras/aplicar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cab, escolhas, autor: $("#cAutor").value }) });
    const d = await r.json(); if (!r.ok) { msg(d.erro, "erro"); return; }
    localStorage.setItem("gm_autor", $("#cAutor").value);
    msg(`Proposta gravada: ${d.novos} item(ns) novo(s) e ${d.atualizados} atualizado(s) no cadastro. Os preços já usam os valores novos.`, "ok");
    hist(d.lista); await conferir();
  });
  $("#cConferir").addEventListener("click", conferir);
  $("#cArq").addEventListener("change", async (e) => {
    const f = e.target.files[0]; if (!f) return;
    if (await ler(f)) { $("#cCola").value = ""; msg(`${itens.length} item(ns) lidos do arquivo. Clique em "Conferir antes × depois".`, "ok"); }
    e.target.value = "";
  });
  async function hist(l) {
    l = l || await (await fetch("/api/compras")).json();
    $("#cHistN").textContent = `(${l.length})`;
    $("#cHist tbody").innerHTML = l.map((p) => `<tr><td>${esc((p.criado_em || "").slice(0, 10).split("-").reverse().join("/"))}</td><td>${esc(p.fornecedor)}</td><td>${esc(p.numero || "—")}</td><td class="num">${p.itens}</td><td class="num">${p.novos}</td><td class="num">${p.atualizados}</td><td>${esc(p.autor)}</td></tr>`).join("") || '<tr><td colspan="7">Nenhuma proposta gravada ainda.</td></tr>';
  }
  $("#cAutor").value = localStorage.getItem("gm_autor") || "";
  $("#cData").value = new Date().toISOString().slice(0, 10);
  hist();
})();
