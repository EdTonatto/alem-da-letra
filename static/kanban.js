"use strict";

function moveIdea(columns, id, destination, before = null) {
  const source = columns.find(c => c.cards.some(card => card.id === id));
  const target = columns.find(c => c.id === destination);
  if (!source || !target || id === before || (before && !target.cards.some(card => card.id === before))) return false;
  const index = source.cards.findIndex(card => card.id === id);
  const [card] = source.cards.splice(index, 1);
  const position = before ? target.cards.findIndex(item => item.id === before) : target.cards.length;
  target.cards.splice(position, 0, card);
  return true;
}

if (typeof module !== "undefined" && module.exports) module.exports = {moveIdea};

if (typeof document !== "undefined") (() => {
  const get = id => document.getElementById(id);
  const boardNode = get("kanbanBoard"), dialog = get("kanbanDialog");
  if (!boardNode) return;
  let tags = [], board = null, busy = false, dragId = null, editing = null;
  let refreshRequired = false;
  const clone = () => JSON.parse(JSON.stringify(board));
  const status = message => get("kanbanStatus").textContent = message;
  const error = (message, inDialog = false) => get(inDialog ? "kanbanDialogError" : "kanbanError").textContent = message;
  const button = (label, css, onClick, title = label) => {
    const b = el("button", css, label);
    b.type = "button"; b.title = title; b.setAttribute("aria-label", title);
    b.disabled = busy || refreshRequired;
    b.addEventListener("click", onClick);
    return b;
  };
  function setBusy(value) {
    busy = value;
    get("kanbanRefresh").disabled = value;
    for (const id of ["kanbanSave","kanbanDelete","kanbanCancel","kanbanCancelTop","kanbanTitle","kanbanNotes","kanbanColumn","kanbanCardTag","kanbanTagManage","kanbanTagName","kanbanTagSave"]) get(id).disabled = value;
    render();
  }
  async function load() {
    if (busy || dialog.open) return;
    error(""); setBusy(true); status("Carregando quadro…");
    try { [board,tags] = await Promise.all([api("kanban"),api("kanban/tags")]); refreshRequired = false; refreshTagControls(); status(""); }
    catch (e) { error(e.message); status(""); }
    finally { setBusy(false); }
  }
  async function save(next) {
    if (busy || refreshRequired) return false;
    error(""); error("", true); setBusy(true); status("Salvando…");
    try {
      board = await api("kanban", {method:"PUT",body:JSON.stringify(next)});
      status("Alterações salvas neste computador.");
      return true;
    } catch (e) {
      if (e.status === 409) refreshRequired = true;
      error(e.message, dialog.open);
      status("Alterações não salvas.");
      return false;
    } finally { setBusy(false); }
  }
  function shiftColumn(id, delta) {
    const next = clone(), index = next.columns.findIndex(c => c.id === id);
    if (index < 0 || !next.columns[index + delta]) return;
    [next.columns[index],next.columns[index+delta]] = [next.columns[index+delta],next.columns[index]];
    save(next);
  }
  function shiftCard(column, id, delta) {
    const next = clone(), cards = next.columns.find(c => c.id === column).cards;
    const index = cards.findIndex(c => c.id === id);
    if (index < 0 || !cards[index+delta]) return;
    [cards[index],cards[index+delta]] = [cards[index+delta],cards[index]];
    save(next);
  }
  function openEditor(kind, columnId = null, cardId = null) {
    if (busy || refreshRequired || !board) return;
    const column = board.columns.find(c => c.id === columnId);
    const card = column?.cards.find(c => c.id === cardId);
    editing = {kind, columnId, cardId};
    get("kanbanDialogTitle").textContent = kind === "column" ? (column ? "Editar coluna" : "Nova coluna") : (card ? "Editar ideia" : "Nova ideia");
    const title = get("kanbanTitle");
    title.maxLength = kind === "column" ? 80 : 200;
    title.value = kind === "column" ? column?.name || "" : card?.title || "";
    get("kanbanNotes").value = card?.notes || "";
    tagOptions(get("kanbanCardTag"), "Sem tag", card?.tag_id||"");
    get("kanbanCardFields").classList.toggle("hidden", kind === "column");
    get("kanbanColumn").replaceChildren(...board.columns.map(c => new Option(c.name, c.id)));
    if (column) get("kanbanColumn").value = column.id;
    get("kanbanDelete").classList.toggle("hidden", kind === "column" ? !column : !card);
    error("", true); dialog.showModal(); title.focus();
  }
  function closeEditor() { if (!busy) dialog.close(); }
  get("kanbanCancel").addEventListener("click", closeEditor);
  get("kanbanCancelTop").addEventListener("click", closeEditor);
  dialog.addEventListener("cancel", e => {if (busy) e.preventDefault();});
  get("kanbanForm").addEventListener("submit", async e => {
    e.preventDefault();
    if (busy || refreshRequired || !editing) return;
    const title = get("kanbanTitle").value.trim();
    if (!title) { error("Informe um título.", true); return; }
    const next = clone(), {kind,columnId,cardId} = editing;
    const column = next.columns.find(c => c.id === columnId);
    if (kind === "column") {
      if (column) column.name = title;
      else next.columns.push({id:crypto.randomUUID(),name:title,cards:[]});
    } else {
      const destination = next.columns.find(c => c.id === get("kanbanColumn").value);
      if (!destination) { error("Selecione uma coluna.", true); return; }
      const card = column?.cards.find(c => c.id === cardId);
      const notes = get("kanbanNotes").value.trim();
      if (card) {
        card.title = title; card.notes = notes; card.tag_id = get("kanbanCardTag").value||null;
        if (destination.id !== columnId) moveIdea(next.columns, cardId, destination.id);
      } else destination.cards.push({id:crypto.randomUUID(),title,notes,tag_id:get("kanbanCardTag").value||null});
    }
    if (await save(next)) dialog.close();
  });
  get("kanbanDelete").addEventListener("click", async () => {
    if (busy || refreshRequired || !editing) return;
    const next = clone(), {kind,columnId,cardId} = editing;
    const column = next.columns.find(c => c.id === columnId);
    if (!column) return;
    if (kind === "column") {
      if (column.cards.length) {error("Mova as ideias para outra coluna antes de excluir esta coluna.", true);return;}
      if (!window.confirm("Excluir esta coluna?")) return;
      next.columns = next.columns.filter(c => c.id !== columnId);
    } else {
      if (!window.confirm("Excluir esta ideia?")) return;
      column.cards = column.cards.filter(card => card.id !== cardId);
    }
    if (await save(next)) dialog.close();
  });
  function tagOptions(select, placeholder, selected="", extra=[]){
    select.replaceChildren(new Option(placeholder,""),...extra,...tags.map(t=>new Option(t.name,t.id)));
    select.value = selected==="none"||tags.some(t=>t.id===selected)?selected:"";
  }
  function refreshTagControls(){
    tagOptions(get("kanbanTagManage"), "+ Nova tag", get("kanbanTagManage").value);
    tagOptions(get("kanbanTagFilter"), "Todas as tags", get("kanbanTagFilter").value, [new Option("Sem tag","none")]);
    get("kanbanTagName").value=tags.find(t=>t.id===get("kanbanTagManage").value)?.name||"";
    get("kanbanTagDelete").disabled=busy||!get("kanbanTagManage").value;
  }
  get("kanbanTagManage").addEventListener("change",refreshTagControls);
  get("kanbanTagFilter").addEventListener("change",render);
  async function changeTag(remove=false){
    if(busy)return;
    const id=get("kanbanTagManage").value, name=get("kanbanTagName").value.trim();
    if(remove&&(!id||!window.confirm("Excluir esta tag? As ideias e os vídeos serão mantidos, mas ficarão sem essa categoria.")))return;
    if(!remove&&!name){get("kanbanTagError").textContent="Informe um nome.";return;}
    get("kanbanTagError").textContent="";setBusy(true);
    try{
      const result=await api("kanban/tags"+(id?"/"+id:""),remove?{method:"DELETE"}:{method:id?"PUT":"POST",body:JSON.stringify({name})});
      [board,tags]=await Promise.all([api("kanban"),api("kanban/tags")]);
      refreshRequired=false;
      tagOptions(get("kanbanTagManage"),"+ Nova tag",remove?"":result.id);
      refreshTagControls();
    }catch(e){get("kanbanTagError").textContent=e.message;}
    finally{setBusy(false);}
  }
  get("kanbanTagForm").addEventListener("submit",e=>{e.preventDefault();return changeTag();});
  get("kanbanTagDelete").addEventListener("click",()=>changeTag(true));
  function clearDrag() {
    dragId = null;
    boardNode.querySelectorAll(".dragging,.drop-before,.drop-target").forEach(n => n.classList.remove("dragging","drop-before","drop-target"));
  }
  function drop(e, columnId, before = null) {
    if (!dragId || busy || refreshRequired) return;
    e.preventDefault(); e.stopPropagation();
    const id = dragId;
    clearDrag();
    const next = clone();
    if (moveIdea(next.columns, id, columnId, before)) save(next);
  }
  function render() {
    const locked = busy || refreshRequired || !board;
    const filter = get("kanbanSearch").value.trim().toLocaleLowerCase("pt-BR");
    const tagFilter=get("kanbanTagFilter").value;
    const filtered=!!filter||!!tagFilter;
    get("kanbanTagDelete").disabled=locked||!get("kanbanTagManage").value;
    boardNode.replaceChildren();
    get("kanbanAddColumn").disabled = locked || board?.columns.length >= 24;
    get("kanbanSave").disabled = locked;
    get("kanbanDelete").disabled = locked;
    if (!board) { get("kanbanCount").textContent = ""; return; }
    const total = board.columns.reduce((n,c) => n+c.cards.length,0);
    get("kanbanCount").textContent = total + (total === 1 ? " ideia" : " ideias") + " · " + board.columns.length + " colunas";
    for (const [index,column] of board.columns.entries()) {
      const panel = el("section","kanban-column");
      const head = el("div","kanban-column-head");
      const heading = el("h2","",column.name);
      const left = button("‹","kanban-icon",()=>shiftColumn(column.id,-1),"Mover coluna para a esquerda");
      const right = button("›","kanban-icon",()=>shiftColumn(column.id,1),"Mover coluna para a direita");
      left.disabled ||= index === 0; right.disabled ||= index === board.columns.length-1;
      head.append(heading,el("span","pill",String(column.cards.length)),left,right,button("✎","kanban-icon",()=>openEditor("column",column.id),"Editar coluna"));
      const items = el("div","kanban-items");
      items.addEventListener("dragover", e => {if(dragId && !locked && !filtered){e.preventDefault();items.classList.add("drop-target");}});
      items.addEventListener("dragleave", e => {if(!items.contains(e.relatedTarget))items.classList.remove("drop-target");});
      items.addEventListener("drop", e => drop(e,column.id));
      let visible = 0;
      for (const [i,card] of column.cards.entries()) {
        const tag=tags.find(t=>t.id===card.tag_id);
        if(tagFilter&&(tagFilter==="none"?!!tag:tag?.id!==tagFilter))continue;
        if (filter && ![card.title,card.notes,tag?.name||""].some(s=>s.toLocaleLowerCase("pt-BR").includes(filter))) continue;
        visible++;
        const item = el("article","kanban-item");
        item.draggable = !locked && !filtered;
        item.addEventListener("dragstart",e=>{
          if (!item.draggable) {e.preventDefault();return;}
          dragId = card.id; e.dataTransfer.setData("text/plain",card.id); e.dataTransfer.effectAllowed = "move"; item.classList.add("dragging");
        });
        item.addEventListener("dragend",clearDrag);
        item.addEventListener("dragover",e=>{if(dragId && dragId!==card.id && !locked && !filtered){e.preventDefault();e.stopPropagation();item.classList.add("drop-before");}});
        item.addEventListener("dragleave",()=>item.classList.remove("drop-before"));
        item.addEventListener("drop",e=>drop(e,column.id,card.id));
        item.append(button(card.title,"kanban-title",()=>openEditor("card",column.id,card.id), "Editar ideia: "+card.title));
        if(tag)item.append(el("span","category-tag",tag.name));
        if (card.notes) item.append(el("p","kanban-notes",card.notes));
        const actions = el("div","kanban-card-actions");
        const up = button("↑","kanban-icon",()=>shiftCard(column.id,card.id,-1),"Mover ideia para cima");
        const down = button("↓","kanban-icon",()=>shiftCard(column.id,card.id,1),"Mover ideia para baixo");
        up.disabled ||= i===0 || filtered; down.disabled ||= i===column.cards.length-1 || filtered;
        actions.append(up,down,button("✎","kanban-icon",()=>openEditor("card",column.id,card.id),"Editar ou mover ideia"));
        item.append(actions);items.append(item);
      }
      if (!visible) items.append(el("p","kanban-empty",filtered?"Nenhuma ideia encontrada.":"Arraste ou adicione uma ideia."));
      const add = button("+ Adicionar ideia","kanban-add",()=>openEditor("card",column.id));
      add.disabled ||= total >= 500;
      panel.append(head,items,add);boardNode.append(panel);
    }
    const addCol = button("+ Nova coluna","kanban-add kanban-new-column",()=>openEditor("column"));
    addCol.disabled ||= board.columns.length >= 24;
    boardNode.append(addCol);
  }
  get("kanbanSearch").addEventListener("input",render);
  get("kanbanRefresh").addEventListener("click",load);
  get("kanbanAddColumn").addEventListener("click",()=>openEditor("column"));
  document.querySelector('[data-page="ideas"]').addEventListener("click",()=>load());
})();
