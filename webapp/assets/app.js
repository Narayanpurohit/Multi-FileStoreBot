const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }
const initData = tg?.initData || "";
const state = { user: null, bots: [], bot: null, tab: "settings", settings: {}, shortener: {}, channels: [], admins: [], stats: {} };
const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function notice(msg) { $("notice").textContent = msg; $("notice").classList.remove("hidden"); setTimeout(() => $("notice").classList.add("hidden"), 4500); }
async function api(path, method="GET", body=null) {
  const res = await fetch(path, {method, headers: {"Authorization": "tma " + initData, ...(body ? {"Content-Type":"application/json"} : {})}, body: body ? JSON.stringify(body) : undefined});
  const raw = await res.text();
  let data = {}; try { data = raw ? JSON.parse(raw) : {}; } catch (_) { data = {}; }
  if (!res.ok) throw new Error(data.message || data.error || raw || "Request failed (" + res.status + ")");
  return data;
}
function statCard(value,label){return '<div class="stat"><strong>'+esc(value)+'</strong><span>'+label+'</span></div>';}
async function boot() {
  if (!initData) { $("bots").innerHTML = '<div class="empty">Open this page from the Manage My Bots button inside your Telegram bot.</div>'; return; }
  try {
    const auth = await fetch("/api/auth",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData})});
    const data = await auth.json(); if(!auth.ok) throw new Error(data.message || data.text || "Telegram login failed");
    state.user = data.user; if(data.user.is_admin) $("admin-entry").classList.remove("hidden"); $("avatar").textContent = (data.user.first_name || "U").slice(0,1).toUpperCase();
    await loadBots();
  } catch(e) { notice(e.message); $("bots").innerHTML = '<div class="empty">Could not authenticate. Close and reopen the Mini App from Telegram.</div>'; }
}
async function loadBots() {
  const data = await api("/api/my-bots"); state.bots=data.bots||[];
  $("bot-count").textContent=state.bots.length+" BOTS";
  $("bots").innerHTML=state.bots.length?state.bots.map(b=>'<button class="bot-card" data-id="'+b.id+'"><div class="bot-card-top"><div class="bot-icon">✦</div><span class="pill '+(b.running?"":"off")+'">'+(b.running?"RUNNING":"STOPPED")+'</span></div><h3>@'+esc(b.username)+'</h3><div class="bot-meta">Worker bot · ID '+b.id+'</div><div class="bot-card-foot"><span><b>'+b.stats.users+'</b> users</span><span>Manage ↗</span></div></button>').join(""):'<div class="empty">No worker bots found on this account yet.</div>';
  document.querySelectorAll(".bot-card").forEach(el=>el.onclick=()=>openBot(el.dataset.id));
}
async function openBot(id) {
  try {
    const data=await api("/api/bots/"+id); state.bot=data.bot; state.settings=data.settings||{}; state.shortener=data.shortener||{}; state.stats=data.stats||{};
    $("bot-list").classList.add("hidden"); $("welcome").classList.add("hidden"); $("dashboard").classList.remove("hidden");
    $("bot-name").textContent="@"+state.bot.username; renderHeader(); await selectTab("settings");
  } catch(e){notice(e.message);}
}
function renderHeader(){
  $("bot-state").textContent=state.bot.running?"● Worker is running":"● Worker is stopped";
  $("bot-state").className="state "+(state.bot.running?"live":"");
  $("quick-stats").innerHTML=statCard(state.stats.users,"TOTAL USERS")+statCard(state.stats.admins,"ADMINS")+statCard(state.stats.channels,"CHANNELS")+statCard(state.stats.banned,"BANNED");
  $("start-action").disabled=state.bot.running; $("stop-action").disabled=!state.bot.running;
}
$("back").onclick=()=>{$("dashboard").classList.add("hidden");$("bot-list").classList.remove("hidden");$("welcome").classList.remove("hidden");state.bot=null;loadBots();};
$("tabs").addEventListener("click",e=>{const b=e.target.closest("[data-tab]");if(b)selectTab(b.dataset.tab);});
async function selectTab(tab){
  state.tab=tab;document.querySelectorAll(".tab").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));
  try {
    if(tab==="channels"){const d=await api("/api/bots/"+state.bot.id+"/channels");state.channels=d.channels;}
    if(tab==="admins"){const d=await api("/api/bots/"+state.bot.id+"/admins");state.admins=d.admins;}
    if(tab==="stats"){state.stats=await api("/api/bots/"+state.bot.id+"/stats");}
    renderTab();
  }catch(e){notice(e.message);}
}
function renderTab(){
 const c=$("tab-content"),s=state.settings,sh=state.shortener;
 if(state.tab==="settings"){
 c.innerHTML='<div class="eyebrow">CORE CONFIGURATION</div><h2>Bot settings</h2><form id="settings-form"><div class="field"><label>Log / storage channel ID</label><input name="log_channel_id" type="number" value="'+esc(state.bot.log_channel_id||"")+'"></div><div class="field"><label>Auto-delete timer (seconds, 0 = off)</label><input name="auto_delete_time" type="number" min="0" max="604800" value="'+esc(s.auto_delete_time||0)+'"></div><div class="toggle-row"><span>Protect forwarded / saved content</span><input name="protect_content" type="checkbox" '+(s.protect_content?'checked':'')+'></div><div class="toggle-row"><span>Permanent file links</span><input name="permanent_link" type="checkbox" '+(s.permanent_link?'checked':'')+'></div><div class="field"><label>Custom caption</label><textarea name="custom_caption">'+esc(s.custom_caption||"")+'</textarea></div><div class="field"><label>Start message</label><textarea name="start_message">'+esc(s.start_message||"")+'</textarea></div><div class="field"><label>Start photo URL</label><input name="start_pic" value="'+esc(s.start_pic||"")+'"></div><div class="field"><label>Force-subscribe photo URL</label><input name="force_pic" value="'+esc(s.force_pic||"")+'"></div><button class="save">Save settings</button></form>';
 $("settings-form").onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);const data={auto_delete_time:Number(f.get("auto_delete_time")),protect_content:f.has("protect_content"),permanent_link:f.has("permanent_link"),custom_caption:f.get("custom_caption"),start_message:f.get("start_message"),start_pic:f.get("start_pic"),force_pic:f.get("force_pic")};try{const d=await api("/api/bots/"+state.bot.id+"/settings","PATCH",{settings:data,log_channel_id:f.get("log_channel_id")});state.settings=d.settings;state.bot.log_channel_id=d.log_channel_id;notice("Settings saved successfully.");}catch(err){notice(err.message);}};
 }
 if(state.tab==="channels"){
 c.innerHTML='<div class="eyebrow">FORCE SUBSCRIBE</div><h2>Channels</h2><form id="channel-form" class="row-form"><input name="channel" placeholder="-1001234567890" required><select name="mode"><option value="off">Join required</option><option value="on">Join request</option></select><button class="save">Add</button></form><div class="item-list">'+(state.channels.length?state.channels.map(x=>'<div class="item"><span>'+x.id+'</span><select data-mode="'+x.id+'"><option value="off" '+(x.mode==="off"?"selected":"")+'>Join required</option><option value="on" '+(x.mode==="on"?"selected":"")+'>Join request</option></select><button data-del-channel="'+x.id+'">Remove</button></div>').join(""):'<div class="empty">No force-sub channels configured.</div>')+'</div>';
 $("channel-form").onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);try{await api("/api/bots/"+state.bot.id+"/channels","POST",{channel_id:f.get("channel"),mode:f.get("mode")});await selectTab("channels");notice("Channel added.");}catch(err){notice(err.message);}};
 c.querySelectorAll("[data-del-channel]").forEach(b=>b.onclick=async()=>{try{await api("/api/bots/"+state.bot.id+"/channels/"+b.dataset.delChannel,"DELETE");await selectTab("channels");}catch(e){notice(e.message);}});
 c.querySelectorAll("[data-mode]").forEach(el=>el.onchange=async()=>{try{await api("/api/bots/"+state.bot.id+"/channels/"+el.dataset.mode,"PATCH",{mode:el.value});notice("Channel mode updated.");}catch(e){notice(e.message);}});
 }
 if(state.tab==="shortener"){
 c.innerHTML='<div class="eyebrow">LINK MONETIZATION</div><h2>Shortener</h2><form id="short-form"><div class="toggle-row"><span>Enable shortener</span><input name="enabled" type="checkbox" '+(sh.enabled?'checked':'')+'></div><div class="field"><label>Shortener domain</label><input name="domain" placeholder="example.com" value="'+esc(sh.domain||"")+'"></div><div class="field"><label>API key '+(sh.api_key_set?'(already saved — leave blank to keep)':'')+'</label><input name="api_key" type="password" autocomplete="new-password" placeholder="Paste new API key"></div><div class="field"><label>Verification expiry (hours)</label><input name="verify_expire" type="number" min="1" max="720" value="'+Math.round((sh.verify_expire||86400)/3600)+'"></div><div class="toggle-row"><span>Show tutorial button</span><input name="tutorial_enabled" type="checkbox" '+(sh.tutorial_enabled?'checked':'')+'></div><div class="field"><label>Tutorial URL</label><input name="tutorial_link" value="'+esc(sh.tutorial_link||"")+'"></div><button class="save">Save shortener</button></form>';
 $("short-form").onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target),data={enabled:f.has("enabled"),domain:f.get("domain"),verify_expire:Number(f.get("verify_expire"))*3600,tutorial_enabled:f.has("tutorial_enabled"),tutorial_link:f.get("tutorial_link")};if(f.get("api_key"))data.api_key=f.get("api_key");try{state.shortener=await api("/api/bots/"+state.bot.id+"/shortener","PATCH",data);notice("Shortener settings saved.");renderTab();}catch(err){notice(err.message);}};
 }
 if(state.tab==="admins"){
 c.innerHTML='<div class="eyebrow">ACCESS CONTROL</div><h2>Bot admins</h2><form id="admin-form" class="row-form"><input name="uid" type="number" placeholder="Telegram user ID" required><button class="save">Add</button></form><div class="item-list">'+(state.admins.length?state.admins.map(id=>'<div class="item"><span>Telegram ID <b>'+id+'</b></span><button data-del-admin="'+id+'">Remove</button></div>').join(""):'<div class="empty">No additional admins.</div>')+'</div>';
 $("admin-form").onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);try{await api("/api/bots/"+state.bot.id+"/admins","POST",{user_id:f.get("uid")});await selectTab("admins");notice("Admin added.");}catch(err){notice(err.message);}};
 c.querySelectorAll("[data-del-admin]").forEach(b=>b.onclick=async()=>{try{await api("/api/bots/"+state.bot.id+"/admins/"+b.dataset.delAdmin,"DELETE");await selectTab("admins");}catch(e){notice(e.message);}});
 }
 if(state.tab==="stats"){
 c.innerHTML='<div class="eyebrow">LIVE DATABASE COUNTS</div><h2>Statistics</h2>'+Object.entries(state.stats).map(([k,v])=>'<div class="metric"><span>'+esc(k.replace(/_/g," ").toUpperCase())+'</span><strong>'+esc(v)+'</strong></div>').join("");
 }
}
async function action(name){
 try{await api("/api/bots/"+state.bot.id+"/actions/"+name,"POST",{});const d=await api("/api/bots/"+state.bot.id);state.bot=d.bot;state.stats=d.stats;renderHeader();notice("Worker "+name+" command completed.");}catch(e){notice(e.message);}
}
$("start-action").onclick=()=>action("start");$("stop-action").onclick=()=>action("stop");$("restart-action").onclick=()=>action("restart");
boot();

async function adminLoad(tab="stats"){
  document.querySelectorAll("[data-admin-tab]").forEach(b=>b.classList.toggle("active",b.dataset.adminTab===tab));
  const c=$("admin-content");
  try{
    if(tab==="stats"){
      const d=await api("/api/admin/overview"); const s=d.stats||{};
      c.innerHTML='<div class="eyebrow">PLATFORM OVERVIEW</div><h2>Global statistics</h2><div class="stats-grid">'+statCard(s.main_users||0,"MAIN USERS")+statCard(s.total_bots||0,"ALL BOTS")+statCard(s.active_bots||0,"RUNNING")+statCard(s.stopped_bots||0,"STOPPED")+'</div>';
    }else if(tab==="bots"){
      const d=await api("/api/admin/bots"); const rows=d.bots||[];
      c.innerHTML='<div class="eyebrow">WORKER FLEET</div><h2>All registered bots</h2><div class="item-list">'+(rows.length?rows.map(b=>'<div class="item"><div><b>@'+esc(b.username)+'</b><br><small>Bot ID '+esc(b.id)+' · Owner '+esc(b.owner_id)+' · '+esc(b.users)+' users</small></div><span class="pill '+(b.running?'':'off')+'">'+(b.running?'RUNNING':'STOPPED')+'</span></div>').join(""):'<div class="empty">No bots registered.</div>')+'</div>';
    }else{
      const d=await api("/api/admin/settings"); const s=d.settings||{};
      c.innerHTML='<form id="main-settings-form">'+
      '<div class="settings-group"><div class="settings-group-title">01 · Branding</div><div class="field"><label>Bot title</label><input name="main_title" maxlength="80" value="'+esc(s.main_title||"Multiple")+'" placeholder="Multiple"></div></div><div class="settings-divider"></div>'+
      '<div class="settings-group"><div class="settings-group-title">02 · Start message & media</div><div class="field"><label>Start message (HTML supported)</label><textarea name="start_message" rows="7">'+esc(s.start_message)+'</textarea></div><div class="toggle-row"><span>Enable start photo</span><input type="checkbox" name="start_photo_enabled" '+(s.start_photo_enabled?'checked':'')+'></div><div class="field"><label>Start photo source</label><select name="start_photo_source"><option value="file_id" '+(s.start_photo_source==="file_id"?"selected":"")+'>Telegram File ID</option><option value="url" '+(s.start_photo_source==="url"?"selected":"")+'>Image URL</option></select></div><div class="field"><label>Start photo File ID / URL</label><input name="start_photo_value" value="'+esc(s.start_photo_value)+'"></div></div><div class="settings-divider"></div>'+
      '<div class="settings-group"><div class="settings-group-title">03 · Community buttons</div><div class="field"><label>Channel URL</label><input name="channel_url" value="'+esc(s.channel_url||'')+'" placeholder="https://t.me/yourchannel"></div><div class="toggle-row"><span>Add Channel button to start message</span><input type="checkbox" name="enable_channel_button" '+(s.enable_channel_button?'checked':'')+'></div><div class="field"><label>Support chat URL / @username</label><input name="support_chat" value="'+esc(s.support_chat||'')+'" placeholder="https://t.me/yourgroup or @support"></div><div class="toggle-row"><span>Add Support button to start message</span><input type="checkbox" name="enable_support_button" '+(s.enable_support_button?'checked':'')+'></div></div><div class="settings-divider"></div>'+
      '<div class="settings-group"><div class="settings-group-title">04 · Access & bot limits</div><div class="field"><label>Force-subscribe channel (username)</label><input name="fsub_channel" value="'+esc(s.fsub_channel||'')+'"></div><div class="field"><label>Force-subscribe image (URL / File ID)</label><input name="force_pic" value="'+esc(s.force_pic)+'"></div><div class="field"><label>Maximum bots per user</label><input type="number" name="max_bots_per_user" min="1" max="100" value="'+esc(s.max_bots_per_user)+'"></div></div><div class="settings-divider"></div>'+
      '<div class="settings-group"><div class="settings-group-title">05 · Runtime & automation</div><div class="field"><label>Default auto-delete (seconds)</label><input type="number" name="default_auto_delete" min="0" value="'+esc(s.default_auto_delete)+'"></div><div class="field"><label>Bot creation cooldown (seconds)</label><input type="number" name="bot_creation_cooldown" min="0" value="'+esc(s.bot_creation_cooldown)+'"></div><div class="field"><label>Hibernation after (hours)</label><input type="number" name="hibernation_hours" min="1" value="'+esc(s.hibernation_hours)+'"></div><div class="field"><label>Telegram worker threads</label><input type="number" name="tg_bot_workers" min="1" max="64" value="'+esc(s.tg_bot_workers)+'"></div></div><div class="settings-divider"></div>'+
      '<div class="settings-group"><div class="settings-group-title">06 · Backend integration</div><div class="field"><label>Backend API URL</label><input name="backend_api_url" value="'+esc(s.backend_api_url)+'"></div><div class="field"><label>Backend API Secret (encrypted at rest)</label><input type="password" name="backend_api_secret" autocomplete="new-password" placeholder="'+(s.backend_api_secret_set?'Already saved — leave blank to keep':'Paste secret')+'"></div></div><button class="save">Save all settings</button></form>';
      $("main-settings-form").onsubmit=async ev=>{ev.preventDefault();const f=new FormData(ev.target);const payload={main_title:f.get("main_title"),channel_url:f.get("channel_url"),support_chat:f.get("support_chat"),enable_channel_button:f.has("enable_channel_button"),enable_support_button:f.has("enable_support_button"),start_message:f.get("start_message"),start_photo_enabled:f.has("start_photo_enabled"),start_photo_source:f.get("start_photo_source"),start_photo_value:f.get("start_photo_value"),fsub_channel:f.get("fsub_channel"),backend_api_url:f.get("backend_api_url"),max_bots_per_user:Number(f.get("max_bots_per_user")),default_auto_delete:Number(f.get("default_auto_delete")),bot_creation_cooldown:Number(f.get("bot_creation_cooldown")),hibernation_hours:Number(f.get("hibernation_hours")),tg_bot_workers:Number(f.get("tg_bot_workers")),force_pic:f.get("force_pic")};if(f.get("backend_api_secret"))payload.backend_api_secret=f.get("backend_api_secret");try{await api("/api/admin/settings","PATCH",payload);notice("Main settings saved in database. Restart the bot for startup-only settings to fully apply.");}catch(err){notice(err.message);}};
    }
  }catch(err){notice(err.message);}
}
$("open-admin").onclick=()=>{$("welcome").classList.add("hidden");$("bot-list").classList.add("hidden");$("admin-entry").classList.add("hidden");$("admin-dashboard").classList.remove("hidden");adminLoad("stats");};
$("admin-back").onclick=()=>{$("admin-dashboard").classList.add("hidden");$("welcome").classList.remove("hidden");$("bot-list").classList.remove("hidden");$("admin-entry").classList.remove("hidden");};
$("admin-tabs").addEventListener("click",ev=>{const b=ev.target.closest("[data-admin-tab]");if(b)adminLoad(b.dataset.adminTab);});
