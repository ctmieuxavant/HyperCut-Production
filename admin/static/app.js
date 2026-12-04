let data={catalogues:[],sources:[],users:[],grants:[],scans:{}};
let selectedSource=null,selectedParent='';
const $=s=>document.querySelector(s);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function notice(message,error=false){let n=$('#notice');n.textContent=message;n.className=error?'error':'';n.style.display='block';setTimeout(()=>n.style.display='none',5500)}
async function api(path,body){let r=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});let j=await r.json();if(!r.ok)throw Error(j.error||'Erreur');return j}
async function refresh(){data=await api('/api/state');render()}
function options(items,key,label,selected){return items.map(x=>`<option value="${x[key]}" ${String(x[key])===String(selected)?'selected':''}>${esc(x[label])}</option>`).join('')}
function view(id){let group=id.startsWith('catalogue-')?'catalogues':'users';document.querySelectorAll(`#${group} .subpage`).forEach(el=>el.classList.toggle('active',el.id===id))}
function render(){
 let prev=Object.fromEntries(['source-catalogue','project-catalogue','grant-user','grant-source'].map(id=>[id,$('#'+id).value]));
 $('#source-catalogue').innerHTML=options(data.catalogues,'id','name',prev['source-catalogue']);
 $('#project-catalogue').innerHTML=options(data.catalogues,'id','name',prev['project-catalogue']);
 $('#grant-user').innerHTML=options(data.users,'id','name',prev['grant-user']);
 $('#grant-source').innerHTML=options(data.sources,'id','label',prev['grant-source']);
 $('#catalogue-overview').innerHTML=data.catalogues.length?data.catalogues.map(c=>`<div class="item"><strong>▣ ${esc(c.name)}</strong><p>${esc(c.database_path||'Ancienne base : choisir un nouvel emplacement pour les nouvelles bases')}</p><button class="small" data-action="manage-catalogue" data-id="${c.id}">Gérer →</button></div>`).join(''):'<p class="empty">Aucune base créée.</p>';
 $('#catalogue-list').innerHTML=data.catalogues.map(c=>`<article><div class="item-title"><strong>▣ ${esc(c.name)}</strong><span class="pill">${data.sources.filter(s=>s.catalogue_id===c.id).length} emplacement(s)</span></div><p class="path">${esc(c.database_path||'Ancienne base sans fichier dédié')}</p>${data.sources.filter(s=>s.catalogue_id===c.id).map(s=>{let scan=data.scans[s.id];let status=scan?.status==='running'?`Scan en cours : ${scan.count}`:s.scan_error?`Erreur : ${esc(s.scan_error)}`:s.scanned_at?`${s.entry_count} éléments · ${s.project_count} projets · ${s.autosave_count} autosaves`:'Pas encore scanné';return `<div class="item"><div class="item-title"><strong>▤ ${esc(s.label)}</strong><div class="controls"><button class="small" data-action="browse" data-id="${s.id}">Arborescence</button><button class="small" data-action="scan" data-id="${s.id}" ${scan?.status==='running'?'disabled':''}>${s.scanned_at?'Rescanner':'Scanner'}</button></div></div><p>${esc(s.root)}</p><p>${status}</p></div>`}).join('')}</article>`).join('')||'<p class="empty">Aucune base créée.</p>';
 $('#user-overview').innerHTML=data.users.length?data.users.map(u=>`<div class="item"><div class="item-title"><strong>${esc(u.name)}</strong><span class="pill">${u.enabled?'Actif':'En attente / désactivé'}</span></div><p>@${esc(u.username)} · ${esc(u.role)} · ${u.has_password?'Mot de passe défini':'Mot de passe à définir'}</p><button class="small" data-action="edit-user" data-id="${u.id}">Modifier →</button></div>`).join(''):'<p class="empty">Aucun compte.</p>';
 $('#user-list').innerHTML=data.users.map(u=>`<div class="item"><div class="item-title"><strong>${esc(u.name)}</strong><button class="small" data-action="edit-user" data-id="${u.id}">Modifier</button></div><p>@${esc(u.username)} · ${esc(u.role)} · ${u.enabled?'Actif':'En attente / désactivé'}</p>${data.grants.filter(g=>g.user_id===u.id).map(g=>`<div class="row"><p>↳ ${esc(data.sources.find(s=>s.id===g.source_id)?.label||'?')} / ${esc(g.relative_path||'(racine)')} · ${g.access==='write'?'Lecture + écriture':'Lecture'}</p><button class="small" data-action="remove-grant" data-id="${g.id}">Retirer</button></div>`).join('')||'<p>Aucun dossier attribué.</p>'}</div>`).join('')||'<p class="empty">Aucun compte.</p>';
 loadProjects().catch(e=>notice(e.message,true));
}
async function loadTree(sourceId,parent=''){selectedSource=Number(sourceId);selectedParent=parent;let source=data.sources.find(s=>s.id===selectedSource);$('#tree-path').textContent=source?`${source.label} / ${parent}`:'Choisir un emplacement.';let entries=await api(`/api/entries?source_id=${sourceId}&parent=${encodeURIComponent(parent)}`);$('#tree').innerHTML=(parent?'<button class="back" data-action="back">← Dossier parent</button>':'')+entries.map(e=>`<button class="${e.kind==='folder'?'folder':''}" data-action="entry" data-kind="${e.kind}" data-path="${esc(e.relative_path)}">${e.kind==='folder'?'▸':'·'} ${esc(e.name)} ${e.kind==='project'?'<span class="pill">Projet</span>':e.kind==='autosave'?'<span class="pill">Autosave</span>':''}</button>`).join('')+(!entries.length?'<p class="empty">Aucun élément indexé ici.</p>':'')}
async function loadProjects(){let id=$('#project-catalogue').value;if(!id){$('#projects').innerHTML='<p class="empty">Choisir une base.</p>';$('#autosaves').innerHTML='';return}let [projects,autosaves]=await Promise.all([api(`/api/projects?catalogue_id=${id}`),api(`/api/autosaves?catalogue_id=${id}`)]);let display=items=>items.map(p=>`<div class="project"><strong>${esc(p.name)}</strong><small>${esc(p.label)} / ${esc(p.relative_path)}</small></div>`).join('');$('#projects').innerHTML=projects.length?display(projects):'<p class="empty">Aucun projet trouvé. Lance le scan.</p>';$('#autosaves').innerHTML=autosaves.length?display(autosaves):'<p class="empty">Aucune sauvegarde automatique trouvée.</p>'}
const formData=form=>Object.fromEntries(new FormData(form).entries());
async function submit(form,path,transform,after){try{let body=formData(form);if(transform)body=transform(body);let state=await api(path,body);form.reset();await refresh();if(after)await after(state,body);notice('Enregistré.')}catch(e){notice(e.message,true)}}
$('#new-catalogue').onsubmit=e=>{e.preventDefault();submit(e.currentTarget,'/api/catalogues',null,async(state,body)=>{let catalogue=state.catalogues.find(c=>c.name===body.name),source=state.sources.find(s=>s.catalogue_id===catalogue.id&&s.root===catalogue.root);await api('/api/scan',{source_id:source.id});await refresh();view('catalogue-manage')})};
$('#import-catalogue').onsubmit=e=>{e.preventDefault();submit(e.currentTarget,'/api/catalogues/import',null,()=>view('catalogue-manage'))};
$('#new-source').onsubmit=e=>{e.preventDefault();submit(e.currentTarget,'/api/sources')};
$('#user-form').onsubmit=e=>{e.preventDefault();submit(e.currentTarget,'/api/users',b=>({...b,enabled:e.currentTarget.elements.enabled.checked}),()=>{$('#user-form-title').textContent='Créer un utilisateur';view('user-manage')})};
$('#grant-form').onsubmit=e=>{e.preventDefault();submit(e.currentTarget,'/api/grants')};
$('#project-catalogue').onchange=()=>loadProjects().catch(e=>notice(e.message,true));
document.addEventListener('click',async e=>{
 let tab=e.target.closest('[data-tab]');if(tab){document.querySelectorAll('.tab,.page').forEach(el=>el.classList.toggle('active',el.dataset.tab===tab.dataset.tab||el.id===tab.dataset.tab));return}
 let v=e.target.closest('[data-view]');if(v){if(v.dataset.view==='user-create'){$('#user-form').reset();$('#user-form-title').textContent='Créer un utilisateur'}view(v.dataset.view);return}
 let pick=e.target.closest('[data-pick]');if(pick){try{let result=await api('/api/choose-directory',{});if(result.path)document.querySelector(`#${pick.dataset.pick} [name="root"]`).value=result.path}catch(err){notice(err.message,true)}return}
 let b=e.target.closest('[data-action]');if(!b)return;try{let action=b.dataset.action,id=Number(b.dataset.id);
  if(action==='manage-catalogue'){view('catalogue-manage');$('#project-catalogue').value=id;await loadProjects()}
  if(action==='browse'){view('catalogue-manage');await loadTree(id)}
  if(action==='scan'){await api('/api/scan',{source_id:id});await refresh();notice('Scan lancé.')}
  if(action==='entry'&&b.dataset.kind==='folder'){await loadTree(selectedSource,b.dataset.path);$('#grant-path').value=b.dataset.path;$('#grant-source').value=selectedSource}
  if(action==='back')await loadTree(selectedSource,selectedParent.split('/').slice(0,-1).join('/'));
  if(action==='edit-user'){let u=data.users.find(x=>x.id===id),f=$('#user-form');for(let key of ['id','name','username','role'])f.elements[key].value=u[key];f.elements.password.value='';f.elements.enabled.checked=!!u.enabled;$('#user-form-title').textContent='Modifier un utilisateur';view('user-create')}
  if(action==='remove-grant'){await api('/api/grants/remove',{id});await refresh();notice('Accès retiré.')}
 }catch(err){notice(err.message,true)}
});
refresh().catch(e=>notice(e.message,true));setInterval(async()=>{if(Object.values(data.scans).some(s=>s.status==='running'))try{await refresh()}catch(e){notice(e.message,true)}},1200);
