"use strict";
(() => {
  const ids = ["openAIUsage", "heygenUsage", "localOpenAIUsage", "localHeygenUsage"];
  const fmt = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 2});
  const number = value => value == null ? "—" : fmt.format(value);
  const money = (value, currency) => {
    if (value == null || !currency) return "—";
    try {
      return new Intl.NumberFormat("pt-BR", {style:"currency", currency, maximumFractionDigits:4}).format(value);
    } catch (_) { return currency + " " + number(value); }
  };
  const note = (root, message, cls="hint") => root.append(el("p",cls,message));
  function metrics(root, entries) {
    const grid = el("div","usage-metrics");
    for (const [label,value,large] of entries) {
      const stat = el("div","usage-stat"+(large?" large":""));
      stat.append(el("span","",label),el("strong","",value));
      grid.append(stat);
    }
    root.append(grid);
  }
  function state(root, result) {
    if (result?.status === "ok") return true;
    note(root,result?.message || "Consulta indisponível.",result?.status==="error"?"error":"notice");
    return false;
  }
  function renderOpenAI(data) {
    const root = $("openAIUsage"); root.replaceChildren();
    if (!state(root,data)) return;
    const costs = data.costs;
    if (state(root,costs)) {
      const totals = Object.entries(costs.totals);
      metrics(root, totals.length ? totals.map(([currency,value])=>["Custo da API · "+currency,money(value,currency),true]) : [["Custo da API",money(0,"USD"),true]]);
    }
    note(root,"GPT / uso de modelos (completions)","usage-label");
    const c = data.completions;
    if (state(root,c)) metrics(root,[
      ["Requisições",number(c.num_model_requests)],
      ["Tokens de entrada",number(c.input_tokens)],
      ["Tokens de saída",number(c.output_tokens)],
      ["Tokens em cache (incluídos na entrada)",number(c.input_cached_tokens)]]);
    note(root,"Totais de toda a organização, não apenas deste Studio. Dados podem ter atraso e não incluem a assinatura do ChatGPT.");
  }
  function renderHeygen(data) {
    const root = $("heygenUsage"); root.replaceChildren();
    if (!state(root,data)) return;
    if (data.billing_type === "wallet") {
      metrics(root,[["Saldo da carteira",money(data.remaining_balance,data.currency),true]]);
    } else if (data.billing_type === "subscription") {
      metrics(root,[["Créditos premium restantes",number(data.premium_credits),true],
        ["Créditos adicionais restantes",number(data.add_on_credits)]]);
    } else if (data.billing_type === "usage_based") {
      metrics(root,[["Gasto atual do ciclo",money(data.spending_current_usd,"USD"),true],
        ["Limite de gasto do ciclo",money(data.spending_cap_usd,"USD")],
        ["Créditos restantes",number(data.remaining_credits)],
        ["Créditos incluídos",number(data.included_credits)]]);
    }
    note(root,"— indica uma métrica não informada pela API.");
  }
  function renderLocal(data) {
    const g = $("localOpenAIUsage"), h = $("localHeygenUsage");
    g.replaceChildren(); h.replaceChildren();
    const o = data.openai, v = data.heygen;
    metrics(g,[["Chamadas registradas",number(o.requests),true],
      ["Tokens registrados",number(o.total_tokens)],["Entrada",number(o.input_tokens)],["Saída",number(o.output_tokens)]]);
    if(o.missing_tokens) note(g,number(o.missing_tokens)+" chamada(s) sem total de tokens informado.","notice");
    if(o.legacy_requests) note(g,"Registros antigos: somente o último uso salvo por projeto, atribuído à data de criação. Novas chamadas são acumuladas.");
    else note(g,"Chamadas que falharam antes de salvar a resposta e projetos apagados podem não aparecer.");
    metrics(h,[["Gerações concluídas",number(v.completed),true],["Minutos de áudio registrados",number(v.seconds/60)],
      ["TTS",number(v.tts)],["Speech-to-Speech",number(v.sts)],["Caracteres TTS",number(v.characters)]]);
    if(v.missing_duration) note(h,number(v.missing_duration)+" geração(ões) sem duração informada.","notice");
    if(v.failed) note(h,number(v.failed)+" trabalho(s) com erro; eventual cobrança não confirmada.","notice");
  }
  let seq = 0;
  async function refresh() {
    const current = ++seq, days = $("usagePeriod").value;
    for (const id of ids) { $(id).replaceChildren(); note($(id),"Consultando…"); }
    $("usageUpdated").textContent = "";
    const query = async (path, render, targets) => {
      try {
        const data = await api(path);
        if (current === seq) render(data);
      } catch (error) {
        if (current === seq) for (const id of targets) {
          $(id).replaceChildren(); note($(id),error.message,"error");
        }
      }
    };
    await Promise.all([
      query("usage/local?days="+days,renderLocal,["localOpenAIUsage","localHeygenUsage"]),
      query("usage/openai?days="+days,renderOpenAI,["openAIUsage"]),
      query("usage/heygen",renderHeygen,["heygenUsage"])
    ]);
    if (current === seq) $("usageUpdated").textContent = "Última consulta: "+new Date().toLocaleString("pt-BR");
  }
  document.querySelector('[data-page="usage"]').addEventListener("click",refresh);
  $("usagePeriod").addEventListener("change",refresh);
  $("refreshUsage").addEventListener("click",refresh);
})();
