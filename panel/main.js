const {entrypoints}=require('uxp');
const {Project,FolderItem,ClipProjectItem,SourceMonitor}=require('premierepro');
entrypoints.setup({panels:{hypercutProduction:{show(){}}}});
const BASE='http://127.0.0.1:8765';
const $=id=>document.getElementById(id);
let token='',locations=[],location=null,folder='',source=null,sourcePath='',destination=null,binStack=[];
function status(message){$('status').textContent=message}
async function api(route,body){
  const headers={};if(token)headers.Authorization=`Bearer ${token}`;
  if(body){headers['Content-Type']='application/json';headers['X-HyperCut-Client']='uxp'}
  const response=await fetch(BASE+route,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined});
  const data=await response.json();if(!response.ok)throw Error(data.error||`Erreur ${response.status}`);return data;
}
function row(container,label,action,onClick){const wrap=document.createElement('div');wrap.className='row';const btn=document.createElement('button');btn.className='name';btn.textContent=label;btn.onclick=()=>run(onClick);wrap.append(btn);if(action){const tag=document.createElement('small');tag.textContent=action;wrap.append(tag)}container.append(wrap);return wrap}
async function run(fn){try{await fn()}catch(error){status(error.message||String(error))}}
async function load(){locations=await api('/api/production/catalogues');$('locations').replaceChildren();locations.forEach(loc=>row($('locations'),`${loc.name} / ${loc.label} / ${loc.access_root||'racine'}`,loc.access,()=>browse(loc,loc.access_root)));status(`${locations.length} emplacement(s) autorisé(s)`)}
async function browse(loc,path){location=loc;folder=path;source=null;sourcePath='';$('inside').hidden=true;$('path').textContent=`${loc.label} / ${path}`;$('back').hidden=path===loc.access_root;const entries=await api(`/api/production/entries?source_id=${loc.source_id}&parent=${encodeURIComponent(path)}`);$('files').replaceChildren();entries.forEach(item=>{const action=item.kind==='folder'?'Dossier':item.kind==='project'?'Projet Premiere':item.kind;row($('files'),item.name,action,async()=>{if(item.kind==='folder')await browse(loc,item.relative_path);else if(item.kind==='project')await openSource(item.relative_path)})})}
async function openSource(relative){
  if(!destination)throw Error('Définir d’abord le projet de montage actif comme destination.');
  const info=await api(`/api/production/project-path?source_id=${location.source_id}&path=${encodeURIComponent(relative)}`);
  if(info.path===destination.path)throw Error('Le projet source est déjà la destination.');
  source=await Project.open(info.path);if(!source)throw Error('Premiere ne peut pas ouvrir ce projet.');
  sourcePath=info.path;$('project-name').textContent=info.name;$('inside').hidden=false;
  await showBin(await source.getRootItem(),[]);status(`Projet source ouvert : ${info.name}`);
}
async function showBin(bin,stack){binStack=stack;$('bin-path').textContent=stack.map(x=>x.name).join(' / ')||'Racine';$('items').replaceChildren();if(stack.length)row($('items'),'← Chutier parent','',()=>showBin(stack.at(-1).bin,stack.slice(0,-1)));
  for(const item of await bin.getItems()){
    let child=null;try{child=FolderItem.cast(item)}catch(_error){}
    if(child){row($('items'),`▸ ${item.name}`,'Chutier',()=>showBin(child,[...stack,{bin,name:item.name}]));continue}
    let clip=null;try{clip=ClipProjectItem.cast(item)}catch(_error){}
    if(!clip)continue;
    if(await clip.isSequence()){
      const seq=await clip.getSequence();if(!seq)continue;
      const line=row($('items'),item.name,'Séquence',async()=>{const ok=await SourceMonitor.openProjectItem(item);if(!ok)throw Error('Ouverture du moniteur source impossible');status(`Séquence chargée : ${item.name}`)});
      const btn=document.createElement('button');btn.className='action';btn.textContent='Importer';btn.onclick=()=>run(async()=>{const ok=await destination.importSequences(sourcePath,[seq.guid]);if(!ok)throw Error('Import de la séquence refusé par Premiere');status(`Séquence ajoutée au projet : ${item.name}`)});line.append(btn);
    }else{
      const media=await clip.getMediaFilePath();if(!media)continue;
      const line=row($('items'),item.name,'Rush',async()=>{const ok=await SourceMonitor.openProjectItem(item);if(!ok)throw Error('Lecture impossible');status(`Rush chargé : ${item.name}`)});
      const btn=document.createElement('button');btn.className='action';btn.textContent='Ajouter';btn.onclick=()=>run(async()=>{
        const access=await api(`/api/production/media-access?path=${encodeURIComponent(media)}`);if(!access.allowed)throw Error('Média hors des dossiers autorisés ou indisponible');
        const root=await destination.getRootItem();const ok=await destination.importFiles([media],true,root,false);
        if(!ok)throw Error('Import du rush refusé par Premiere');status(`Rush ajouté au projet, média conservé sur le disque : ${item.name}`);
      });line.append(btn);
    }
  }
}
$('login').onsubmit=event=>{event.preventDefault();run(async()=>{const data=Object.fromEntries(new FormData(event.currentTarget).entries());const result=await api('/api/production/login',data);if(!result.token)throw Error('Jeton de connexion manquant');token=result.token;$('auth').hidden=true;$('workspace').hidden=false;$('logout').hidden=false;await load()})};
$('logout').onclick=()=>run(async()=>{await api('/api/production/logout',{});token='';source=null;destination=null;$('workspace').hidden=true;$('auth').hidden=false;$('logout').hidden=true;status('Déconnecté')});
$('destination').onclick=()=>run(async()=>{destination=await Project.getActiveProject();if(!destination)throw Error('Ouvrir d’abord un projet Premiere de montage.');$('target').textContent=`Destination : ${destination.name||destination.path}`;status('Projet de montage défini')});
$('back').onclick=()=>run(()=>browse(location,folder.split('/').slice(0,-1).join('/')));
$('root-bin').onclick=()=>run(async()=>{if(source)await showBin(await source.getRootItem(),[])});
run(async()=>{
  try{
    const response=await fetch(BASE+'/api/production/me');
    if(response.status===401||response.ok)status('Admin HyperCut joignable. Connecte-toi.');
    else status(`Admin HyperCut répond avec une erreur HTTP ${response.status}.`);
  }catch(error){
    const message=String(error.message||error);
    status(message.includes('Manifest entry not found')
      ? 'Premiere refuse l’accès au service local UXP. La connexion du panneau doit être corrigée.'
      : `Connexion à Admin impossible : ${message}`);
  }
});
