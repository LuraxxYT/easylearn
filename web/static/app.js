const $=s=>document.querySelector(s);let activeSession=null;let activityTimer=null;let queueTimer=null;let progressTimer=null;function startActivity(id){activeSession=id;if(activityTimer)clearInterval(activityTimer);const ping=()=>api("/api/session/"+encodeURIComponent(activeSession)+"/activity",{method:"POST"}).catch(()=>{});ping();activityTimer=setInterval(ping,30000)}window.addEventListener("pagehide",()=>{if(activityTimer)clearInterval(activityTimer);if(queueTimer)clearTimeout(queueTimer);stopProgressPolling()});async function api(url,opts={}){const r=await fetch(url,{...opts,headers:{"Content-Type":"application/json",...(opts.headers||{})}});const d=await r.json().catch(()=>({detail:r.statusText}));if(!r.ok)throw Error(d.detail||"Fehler");return d}function say(t){$("#status").textContent=t}
function showProgress(percent,stage,detail="Die VM wird auf dem Worker erstellt. Bitte diese Seite geöffnet lassen.") {
  const panel=$("#vm-progress");
  panel.hidden=false;
  const value=Math.max(0,Math.min(100,Number(percent)||0));
  $("#progress-fill").style.width=value+"%";
  $("#progress-percent").textContent=value+"%";
  $("#progress-stage").textContent=stage||"Android-VM wird vorbereitet …";
  $("#vm-progress").setAttribute("aria-label","Android-Erstellung: "+value+" Prozent");
  $("#progress-detail").textContent=detail;
}
function stopProgressPolling(){if(progressTimer){clearInterval(progressTimer);progressTimer=null}}
async function pollSession(sessionId,code){
  try{
    const s=await api("/api/session/"+encodeURIComponent(sessionId));
    showProgress(s.progress,s.stage,s.error||"Status: "+(s.status==="requested"?"Auftrag wartet auf den Worker":s.status==="starting"?"Android wird eingerichtet":s.status==="running"?"Android ist bereit":"VM wird vorbereitet")+". Bitte diese Seite geöffnet lassen.");
    if(s.status==="running"){
      stopProgressPolling();
      startActivity(sessionId);
      $("#progress-detail").textContent="Android ist bereit. Die Streaming-Oberfläche wird direkt hier in EasyLearn geladen …";
      if(s.stream_url){
        const frame=$("#stream-frame");
        const streamAddress=new URL(s.stream_url,window.location.href);
        if(["localhost","127.0.0.1","[::1]","::1"].includes(streamAddress.hostname.toLowerCase())) streamAddress.hostname=window.location.hostname;
        const target=streamAddress.href.replace(/\/?$/,"/");
        if(frame.dataset.src!==target){frame.src=target;frame.dataset.src=target}
        $("#stream-container").hidden=false;
      }else{
        $("#progress-detail").textContent="Android läuft. Der Streaming-Dienst meldet noch keine Adresse. Diese Seite bleibt geöffnet.";
      }
    }else if(s.status==="failed"){
      stopProgressPolling();
      showProgress(0,"VM-Erstellung fehlgeschlagen",s.error||"Der Worker konnte Android nicht starten.");
      say("Die Android-VM konnte nicht erstellt werden.");
    }else if(s.status==="stopping"||s.status==="stopped"){
      stopProgressPolling();
      showProgress(s.progress,s.stage||"Android wurde beendet");
    }
  }catch(e){$("#progress-detail").textContent="Statusabfrage fehlgeschlagen: "+e.message}
}
async function connectWithCode(code){
  try{
    const d=await api("/api/connect",{method:"POST",body:JSON.stringify({code})});
    if(d.session_id){
      $("#stream-container").hidden=true;
      showProgress(d.progress??4,d.stage||"Worker hat den Auftrag erhalten");
      stopProgressPolling();
      progressTimer=setInterval(()=>pollSession(d.session_id,code),2000);
      await pollSession(d.session_id,code);
    }else{
      $("#stream-container").hidden=true;
      $("#vm-progress").hidden=true;
      say("Warteschlange · Position "+d.position+" · Suche freie Android-Instanz …");
      queueTimer=setTimeout(()=>connectWithCode(code),5000);
    }
  }catch(x){say(x.message)}
}
$("#connect").onsubmit=async e=>{
  e.preventDefault();
  if(queueTimer)clearTimeout(queueTimer);
  stopProgressPolling();
  if(activityTimer){clearInterval(activityTimer);activityTimer=null}
  $("#stream-container").hidden=true;
  $("#vm-progress").hidden=true;
  $("#stream-frame").src="about:blank";
  delete $("#stream-frame").dataset.src;
  const code=$("#code").value.trim().toUpperCase();
  say("Prüfe Zugangscode …");
  await connectWithCode(code);
};
$("#login").onsubmit=async e=>{e.preventDefault();try{await api("/api/admin/login",{method:"POST",body:JSON.stringify({password:$("#password").value})});$("#panel").hidden=false;await refresh()}catch(x){alert(x.message)}};
async function refresh(){try{const d=await api("/api/admin/overview");$("#stats").innerHTML='<div class="cards">'+[['Nodes',d.nodes.length],['Aktive VMs',d.sessions.filter(x=>["running","starting","requested"].includes(x.status)).length],['Benutzer',d.users.length],['Wartende',d.queue.length]].map(x=>'<div class="metric"><span class="mutedsmall">'+x[0]+'</span><b>'+x[1]+'</b></div>').join("")+'</div>';$("#vmram").value=d.settings.vm_ram_mb;$("#reserve").value=d.settings.reserve_mb;$("#disk").value=d.settings.disk_gb;$("#tables").innerHTML='<div class="tablebox"><h3>Nodes</h3><table><tr><th>Name</th><th>Typ</th><th>OS</th><th>RAM</th><th>CPU</th><th>Status</th><th>GPU</th><th>VM-Speicherort</th><th>Aktion</th></tr>'+d.nodes.map(n=>'<tr><td>'+n.name+'</td><td>'+(n.role==='master'?'Master':'Worker')+'</td><td>'+n.os+'</td><td>'+Math.round(n.total_mb/1024)+' GB</td><td>'+n.cpu.toFixed(1)+'%</td><td>'+(n.online?'Online':'Offline')+'</td><td>'+n.gpu_name+'</td><td>'+n.storage_path+'</td><td>'+(n.role==='master'?'fest':'<button data-storage="'+n.id+'" data-path="'+n.storage_path+'">Pfad ändern</button>')+'</td></tr>').join("")+'</table></div><div class="tablebox"><h3>Benutzer</h3><table><tr><th>Name</th><th>Status</th><th>RAM / VM</th><th>Disk / VM</th><th>Aktion</th></tr>'+d.users.map(u=>'<tr><td>'+u.label+'</td><td>'+(u.enabled?'Aktiv':'Gesperrt')+'</td><td>'+(u.vm_ram_mb?Math.round(u.vm_ram_mb/1024)+' GB':'Standard')+'</td><td>'+(u.vm_disk_gb?u.vm_disk_gb+' GB':'Standard')+'</td><td><button data-resources="'+u.id+'" data-ram="'+(u.vm_ram_mb||'')+'" data-disk="'+(u.vm_disk_gb||'')+'">Ressourcen</button> <button data-uid="'+u.id+'" data-enabled="'+(!u.enabled)+'">'+(u.enabled?'Sperren':'Aktivieren')+'</button> <button data-delete-user="'+u.id+'" data-user-label="'+u.label.replace(/"/g,'&quot;')+'">Löschen</button></td></tr>').join("")+'</table></div><div class="tablebox"><h3>Warteschlange</h3>'+d.queue.map((q,i)=>'<p>'+(i+1)+'. '+q.label+'</p>').join("")+'</div>';document.querySelectorAll("[data-uid]").forEach(b=>b.onclick=async()=>{await api('/api/admin/users/'+b.dataset.uid+'/enabled?enabled='+b.dataset.enabled,{method:'POST'});refresh()});document.querySelectorAll("[data-delete-user]").forEach(b=>b.onclick=async()=>{const label=b.dataset.userLabel||"diesen Benutzer";if(!confirm("Benutzerkonto \""+label+"\" wirklich dauerhaft löschen? Der Zugangscode wird sofort ungültig. Eine laufende Android-VM wird zuerst beendet."))return;try{const d=await api('/api/admin/users/'+encodeURIComponent(b.dataset.deleteUser),{method:'DELETE'});if(d.pending)alert(d.message);await refresh()}catch(e){alert(e.message)}});document.querySelectorAll("[data-resources]").forEach(b=>b.onclick=async()=>{const ram=prompt("RAM pro Android-VM in MB (leer = globaler Standard):",b.dataset.ram);if(ram===null)return;const disk=prompt("Speicherplatz pro Android-VM in GB (leer = globaler Standard):",b.dataset.disk);if(disk===null)return;try{await api('/api/admin/users/'+b.dataset.resources+'/resources',{method:'POST',body:JSON.stringify({vm_ram_mb:ram.trim()?Number(ram):null,vm_disk_gb:disk.trim()?Number(disk):null})});await refresh()}catch(e){alert(e.message)}});document.querySelectorAll("[data-storage]").forEach(b=>b.onclick=async()=>{const path=prompt("Neuer VM-Speicherort für diesen Worker:",b.dataset.path);if(path){await api('/api/admin/nodes/'+b.dataset.storage+'/storage',{method:'POST',body:JSON.stringify({storage_path:path})});refresh()}})}catch(e){alert(e.message)}}
$("#refresh").onclick=refresh;$("#newuser").onsubmit=async e=>{e.preventDefault();try{const d=await api("/api/admin/users",{method:"POST",body:JSON.stringify({label:$("#label").value||"User",vm_ram_mb:$("#userram").value?+$("#userram").value:null,vm_disk_gb:$("#userdisk").value?+$("#userdisk").value:null})});$("#newcode").textContent="Einmaliger Zugangscode: "+d.code;refresh()}catch(x){alert(x.message)}};
$("#newnode").onsubmit=async e=>{e.preventDefault();try{const d=await api("/api/admin/nodes",{method:"POST",body:JSON.stringify({name:$("#nodename").value,os:$("#nodeos").value,storage_path:$("#nodepath").value,role:"worker"})});$("#nodetoken").textContent="Node-ID: "+d.id+" · Token (jetzt sichern): "+d.token}catch(x){alert(x.message)}};
$("#settings").onsubmit=async e=>{e.preventDefault();try{await api("/api/admin/settings",{method:"POST",body:JSON.stringify({vm_ram_mb:+$("#vmram").value,reserve_mb:+$("#reserve").value,disk_gb:+$("#disk").value})});alert("Einstellungen gespeichert.");refresh()}catch(x){alert(x.message)}};

$("#addmaster").onclick=async()=>{try{const d=await api("/api/admin/master",{method:"POST"});$("#mastertoken").textContent="Master-ID: "+d.id+" · Token (jetzt sichern): "+d.token+" · Speicherort: "+d.storage_path;refresh()}catch(e){alert(e.message)}};

async function refreshAndroidImage(){
  const target=$("#image-status");
  if(!target) return;
  try{
    const d=await api("/api/admin/android-image");
    target.textContent=(d.state||"unknown")+": "+(d.message||"");
  }catch(e){target.textContent="Status nicht verfügbar: "+e.message}
}
const imageButton=$("#download-image");
if(imageButton){
  imageButton.onclick=async()=>{
    imageButton.disabled=true;
    try{
      const d=await api("/api/admin/android-image",{method:"POST"});
      $("#image-status").textContent=(d.state||"started")+": "+(d.message||"Download gestartet.");
      await refreshAndroidImage();
    }catch(e){$("#image-status").textContent="Fehler: "+e.message}
    finally{imageButton.disabled=false}
  };
}
const adminPanel=$("#panel");
if(adminPanel){
  const observer=new MutationObserver(()=>{
    if(!adminPanel.hidden) refreshAndroidImage();
  });
  observer.observe(adminPanel,{attributes:true,attributeFilter:["hidden"]});
}

if($("#image-status")) setInterval(()=>{if($("#panel")&&!$("#panel").hidden) refreshAndroidImage()},5000);


// True browser fullscreen: request fullscreen on the document root so browser chrome disappears.
const streamFullscreenButton=$("#stream-fullscreen");
if(streamFullscreenButton){
  streamFullscreenButton.addEventListener("click",async()=>{
    try{
      if(document.fullscreenElement){await document.exitFullscreen();}
      else if(document.documentElement.requestFullscreen){await document.documentElement.requestFullscreen();}
      else {say("Dieser Browser unterstützt den Vollbildmodus nicht.");}
    }catch(e){say("Vollbild fehlgeschlagen: "+(e.message||"Browser hat die Anfrage abgelehnt."));}
  });
  document.addEventListener("fullscreenchange",()=>{
    const active=!!document.fullscreenElement;
    streamFullscreenButton.textContent="⛶";
    streamFullscreenButton.setAttribute("aria-label",active?"Vollbild aktiv":"Android im Vollbild öffnen");
  });
}
