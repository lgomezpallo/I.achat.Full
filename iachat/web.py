import hashlib

from .icon import render_icon

HTML = r"""<!doctype html>
<html lang="es"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#10151e"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent"><meta name="apple-mobile-web-app-title" content="IAchat"><link rel="manifest" href="/manifest.webmanifest"><link rel="icon" type="image/png" sizes="192x192" href="/icons/icon-192.png?v=0"><link rel="apple-touch-icon" href="/icons/icon-192.png?v=0">
<title>IAchat</title><script>try{if(localStorage.getItem('iachat.theme')==='light')document.documentElement.dataset.theme='light'}catch(e){}</script>
<style>
:root{color-scheme:dark;--bg:#10151e;--panel:#181f2b;--edge:#303949;--txt:#f0f3fb;--muted:#aab6cb;--accent:#759bf7;--bubble:#304363;--btn:#222c3b;--btn2:#29374b;--btn3:#354d72;--item:#293447;--sheet:#1b2432;--avatar:#263851;--avatar-txt:#b6d1ff;--code:#273246;--pre:#1b2534;--link:#9dbbff;--sent:#d1ddf3;--danger:#ff9da7;--on-accent:#091326;--hl:#2b3d59;--toast:#243146}
html[data-theme=light]{color-scheme:light;--bg:#f4f6fa;--panel:#ffffff;--edge:#d3dced;--txt:#16202e;--muted:#5b6a80;--accent:#2f63cc;--bubble:#d7e5ff;--btn:#e7edf7;--btn2:#e3eaf6;--btn3:#cddffb;--item:#e9eff8;--sheet:#ffffff;--avatar:#dce7fb;--avatar-txt:#1e4f9c;--code:#e9eff9;--pre:#f2f5fb;--link:#1a56c4;--sent:#243752;--danger:#bf2438;--on-accent:#ffffff;--hl:#cddffb;--toast:#ffffff}
*{box-sizing:border-box}html,body{margin:0;height:100%;font:15px/1.5 system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--txt)}
button,textarea,input,select{font:inherit}button{cursor:pointer;border:0;color:inherit}
.shell{max-width:940px;margin:0 auto;height:100dvh;display:flex;flex-direction:column;position:relative}
header{height:62px;min-height:62px;display:flex;align-items:center;justify-content:space-between;padding:6px 17px;border-bottom:1px solid var(--edge)}
.brand{text-align:center}.brand strong{font-size:19px;font-weight:650;letter-spacing:.1px}.brand small{display:block;font-size:11px;color:var(--muted);line-height:15px}
.iconbtn{width:43px;height:43px;border-radius:15px;background:var(--btn);font-size:25px;display:grid;place-items:center}
/* Icons are inline SVG in currentColor, so they follow the theme and stay crisp. */
.i{width:22px;height:22px;display:block;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}.i.sm{width:20px;height:20px}
#messages{flex:1;min-height:0;overflow-y:auto;padding:18px 18px 12px;display:flex;flex-direction:column;gap:17px;scrollbar-width:thin}
.msg{max-width:88%;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.56;font-size:15px}
.user{align-self:flex-end;background:var(--bubble);border-radius:20px 20px 6px 20px;padding:12px 16px}.sent-image{display:block;max-width:100%;width:auto;max-height:260px;border-radius:12px;margin-top:8px;object-fit:contain}.gen-image{display:block;max-width:min(100%,420px);width:auto;height:auto;border-radius:12px;margin:10px 0;border:1px solid var(--edge)}.sent-file{font-size:12px;color:var(--sent);margin-top:6px}.gen-audio{display:block;width:min(100%,340px);margin:8px 0}
.assistant{align-self:flex-start;padding:4px 4px 4px 33px;position:relative}
.assistant:before{content:'✦';position:absolute;top:5px;left:0;width:24px;height:24px;border-radius:9px;background:var(--avatar);color:var(--avatar-txt);display:grid;place-items:center;font-size:12px}
.assistant p{margin:0 0 10px;white-space:pre-wrap}.assistant p:last-child{margin-bottom:0}.assistant h3,.assistant h4,.assistant h5,.assistant h6{margin:13px 0 7px;font-size:15px;line-height:1.35}.assistant ul,.assistant ol{margin:6px 0 12px;padding-left:23px}.assistant li{margin:4px 0}.assistant pre{overflow-x:auto;background:var(--pre);border:1px solid var(--edge);border-radius:9px;padding:10px;white-space:pre;font-size:13px}.assistant code{background:var(--code);padding:2px 4px;border-radius:4px}.assistant pre code{background:transparent;padding:0}.assistant table{border-collapse:collapse;display:block;max-width:100%;overflow-x:auto;margin:10px 0;font-size:13px}.assistant th,.assistant td{border:1px solid var(--edge);padding:7px 9px;text-align:left;vertical-align:top;min-width:145px;overflow-wrap:normal;word-break:normal}.assistant a{color:var(--link);text-decoration:underline}
.response-meta{display:block;margin-top:7px;color:var(--muted);font-size:11px;line-height:1.4;opacity:.85;font-variant-numeric:tabular-nums}.error{color:var(--danger)}.waiting{color:var(--muted);font-size:11px;line-height:1.4}.empty{margin:auto;text-align:center;color:var(--muted);font-size:17px}
.bottom{border-top:1px solid var(--edge);background:var(--bg);padding:9px 16px max(13px,env(safe-area-inset-bottom))}
.composer{display:flex;gap:8px;align-items:flex-end;padding:8px;border:1px solid var(--edge);border-radius:22px;background:var(--panel)}
.attachment-menu{margin:0 0 8px;padding:6px;background:var(--panel);border:1px solid var(--edge);border-radius:15px;max-width:270px;box-shadow:0 6px 20px #0004}.attachment-menu[hidden]{display:none}.attachment-menu button{display:flex;align-items:center;gap:9px;width:100%;padding:12px;text-align:left;background:transparent;border-radius:10px}.attachment-menu button:hover,.attachment-menu button:focus-visible{background:var(--btn2);outline:2px solid var(--accent)}.attachment-menu span{color:var(--muted);font-size:12px;margin-left:auto}.attach[aria-expanded="true"]{background:var(--btn3)}
#input{flex:1;min-width:0;resize:none;min-height:39px;max-height:134px;padding:9px 5px;border:0;outline:0;background:transparent;color:var(--txt)}
#input::placeholder{color:var(--muted)}.attach{min-width:42px;height:39px;padding:0 9px;border:1px solid var(--edge);border-radius:13px;background:var(--btn2);color:var(--txt);display:flex;align-items:center;justify-content:center;gap:6px;font-size:13px;font-weight:600;flex-shrink:0}
.attach:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.mic.recording{background:#7a2b39;color:#fff;animation:iarec 1.4s ease-in-out infinite}
@keyframes iarec{50%{opacity:.5}}
.attach-icon{display:flex;align-items:center;justify-content:center}
@media(max-width:380px){.attach-label{display:none}.attach{width:42px;padding:0}}
.send{width:39px;height:39px;border-radius:14px;background:var(--accent);color:var(--on-accent);font-size:23px;font-weight:700;display:grid;place-items:center}.send .i{width:19px;height:19px;stroke-width:2.2}.send:disabled{opacity:.45}
.selected-file{display:inline-flex;align-items:center;gap:5px;margin:3px;padding:4px 7px;border:1px solid var(--edge);border-radius:10px;background:var(--panel);max-width:100%}.selected-file button{background:var(--btn3);border-radius:8px;padding:0 7px;font-size:17px}.selected-file span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.note{text-align:center;color:var(--muted);font-size:10px;margin:7px 0 0}
#drawer,#settingsDrawer{position:absolute;z-index:8;top:0;bottom:0;left:0;width:min(85vw,320px);background:var(--sheet);border-right:1px solid var(--edge);padding:19px;box-shadow:12px 0 60px #0008;display:none;overflow:auto}
#drawer.open,#settingsDrawer.open{display:block}.drawer-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:18px}
.history-item{width:100%;padding:12px;text-align:left;background:var(--item);border-radius:12px;margin-bottom:9px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#bulkDelete:disabled{opacity:.5}
#login{position:absolute;inset:0;z-index:12;background:var(--bg);display:flex;align-items:center;justify-content:center;padding:24px}
.loginbox{width:min(100%,370px);padding:24px;background:var(--panel);border-radius:22px;border:1px solid var(--edge);display:grid;gap:14px}
.loginbox h2{margin:0;font-size:24px}.loginbox p{color:var(--muted);margin:0}
.loginbox input{border:1px solid var(--edge);background:var(--bg);color:var(--txt);padding:13px;border-radius:12px;width:100%}
.loginbox button{background:var(--accent);color:var(--on-accent);border-radius:12px;padding:12px;font-weight:650}
#loginError{color:var(--danger);font-size:12px}
.msg-actions{display:flex;gap:12px;margin-top:7px;flex-wrap:wrap}.msg-actions button{background:transparent;color:var(--muted);font-size:11px;padding:2px 0}.msg-actions button:hover,.msg-actions button:focus-visible{color:var(--accent)}
.msg.highlight{outline:2px solid var(--accent);outline-offset:6px;border-radius:12px;animation:iaflash 2.4s ease-out}
@keyframes iaflash{0%{background:var(--hl)}100%{background:transparent}}
.conv-menu{position:fixed;z-index:40;background:var(--sheet);border:1px solid var(--edge);border-radius:13px;padding:6px;box-shadow:0 14px 42px #000a;display:grid;min-width:192px}
.conv-menu button{background:transparent;text-align:left;padding:10px 12px;border-radius:9px;font-size:14px}.conv-menu button:hover{background:var(--btn2)}
.history-item .pin{color:var(--accent);margin-right:4px}
.usage-line{font-size:12px;color:var(--muted);margin:2px 0 10px}
.hidden{display:none!important}
.findbar{display:flex;gap:6px;align-items:center;padding:8px 16px;border-bottom:1px solid var(--edge);background:var(--panel)}
.findbar input{flex:1;min-width:0;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:11px;padding:8px 10px}
.findbar button{min-width:36px;height:34px;border-radius:10px;background:var(--btn2);display:inline-flex;align-items:center;justify-content:center}
.find-status{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.attach.stop{background:#7a2b39;color:#fff;border-width:0}
.toasts{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(104px + env(safe-area-inset-bottom));z-index:60;display:flex;flex-direction:column;gap:8px;width:min(94vw,520px);pointer-events:none}
.toast{pointer-events:auto;display:flex;gap:10px;align-items:flex-start;background:var(--toast);border:1px solid var(--edge);border-radius:13px;padding:11px 13px;font-size:13px;line-height:1.45;box-shadow:0 12px 34px #0007}
.toast.error{border-color:#b4525f}
.toast button{background:transparent;color:var(--accent);font-weight:650;white-space:nowrap}
.toast .dismiss{color:var(--muted);font-size:17px;line-height:1;padding:0 1px}
.sources{margin-top:6px;font-size:12px;color:var(--muted);line-height:1.6;display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline}
.sources strong{font-weight:600}
.sources a{color:var(--accent);text-decoration:none;max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sources a:hover{text-decoration:underline}
</style></head><body>
<div class="shell">
<header><button id="history" class="iconbtn" aria-label="Conversaciones" title="Conversaciones"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h11"/></svg></button><div class="brand"><strong>IAchat</strong><small>Tu espacio de ideas</small></div><button id="find" class="iconbtn" aria-label="Buscar en esta conversación" title="Buscar en este chat"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.4"/><path d="M15.8 15.8 20 20"/></svg></button><button id="settings" class="iconbtn" aria-label="Opciones" title="Opciones"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12.2 2h-.4a2 2 0 0 0-2 2v.1a2 2 0 0 1-1 1.8l-.4.2a2 2 0 0 1-2 0l-.2-.1a2 2 0 0 0-2.7.8l-.2.3a2 2 0 0 0 .7 2.7l.2.1a2 2 0 0 1 1 1.7v.5a2 2 0 0 1-1 1.7l-.2.1a2 2 0 0 0-.7 2.8l.2.3a2 2 0 0 0 2.7.8l.2-.1a2 2 0 0 1 2 0l.3.2a2 2 0 0 1 1 1.8v.1a2 2 0 0 0 2 2h.5a2 2 0 0 0 2-2v-.1a2 2 0 0 1 1-1.8l.4-.2a2 2 0 0 1 2 0l.2.1a2 2 0 0 0 2.7-.8l.2-.3a2 2 0 0 0-.7-2.8l-.2-.1a2 2 0 0 1-1-1.7v-.5a2 2 0 0 1 1-1.7l.2-.1a2 2 0 0 0 .7-2.7l-.2-.3a2 2 0 0 0-2.7-.8l-.2.1a2 2 0 0 1-2 0l-.4-.2a2 2 0 0 1-1-1.8V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/></svg></button><button id="new" class="iconbtn" aria-label="Nuevo chat" title="Nuevo chat"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/><path d="M12.5 8v7.4M8.8 11.7h7.4"/></svg></button></header>
<div id="findBar" class="findbar hidden" role="search" aria-label="Buscar en esta conversación"><input id="findInput" type="search" placeholder="Buscar en este chat" autocomplete="off" aria-label="Texto a buscar"><span id="findStatus" class="find-status"></span><button type="button" id="findPrev" aria-label="Coincidencia anterior" title="Anterior">↑</button><button type="button" id="findNext" aria-label="Siguiente coincidencia" title="Siguiente">↓</button><button type="button" id="findClose" aria-label="Cerrar búsqueda" title="Cerrar">×</button></div>
<main id="messages" aria-live="polite"><div class="empty" id="empty">¿En qué te puedo ayudar?</div></main>
<div class="bottom">
<button type="button" id="reminderNotice" class="history-item hidden" style="margin:0 0 8px"></button>
<div class="attachment-menu" id="attachmentMenu" hidden><button type="button" id="pickImages">🖼️ Imagen <span>JPG, PNG o WebP</span></button><button type="button" id="takePhoto">📷 Cámara <span>Sacar una foto</span></button><button type="button" id="recordVoice">🎙️ Grabar nota de voz <span>Se transcribe al enviar</span></button><button type="button" id="pickAudio">🎧 Audio <span>MP3, M4A, OGG, WAV, WebM o FLAC</span></button><button type="button" id="pickDocuments">📄 Documento <span>PDF, Word, Excel, EPUB, PowerPoint, texto y más</span></button><button type="button" id="composeFile">✦ Crear archivo <span>TXT, MD, CSV, JSON, HTML, PDF, Word, Excel</span></button></div>
<form id="form" class="composer"><button type="button" class="attach" aria-expanded="false" aria-controls="attachmentMenu" title="Adjuntar imagen o documento" aria-label="Abrir menú de adjuntos"><span class="attach-icon" aria-hidden="true"><svg class="i sm" viewBox="0 0 24 24"><path d="m21.4 11-9.2 9.2a6 6 0 0 1-8.5-8.5l8.6-8.6A4 4 0 1 1 18 8.8l-8.6 8.6a2 2 0 0 1-2.8-2.8l8.5-8.5"/></svg></span></button><input type="file" id="attachments" multiple hidden><input type="file" id="imageAttachments" accept="image/jpeg,image/png,image/webp" multiple hidden><input type="file" id="cameraAttachment" accept="image/*" capture="environment" hidden><input type="file" id="audioAttachments" accept=".mp3,.m4a,.mp4,.mpeg,.mpga,.ogg,.oga,.opus,.wav,.webm,.flac,audio/*" multiple hidden><textarea id="input" rows="1" placeholder="Escribí un mensaje…"></textarea><button class="attach mic" type="button" id="dictate" title="Dictar mensaje" aria-label="Dictar mensaje por voz" aria-pressed="false"><svg class="i sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="2.6" width="6" height="11" rx="3"/><path d="M5.5 11.6a6.5 6.5 0 0 0 13 0M12 18.1V21"/></svg></button><button class="attach mic" type="button" id="voiceMode" title="Conversación por voz: escucha, responde y vuelve a escuchar" aria-label="Conversación por voz" aria-pressed="false"><svg class="i sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="3" y="13.5" width="4" height="7" rx="2"/><rect x="17" y="13.5" width="4" height="7" rx="2"/></svg></button><button class="attach stop hidden" type="button" id="stopSend" aria-label="Detener la respuesta" title="Detener">■</button><button class="send" aria-label="Enviar"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19.5V5M6.5 10.5 12 5l5.5 5.5"/></svg></button></form>
<p id="selectedFiles" class="note"></p><p id="note" class="note">Revisá la información importante antes de usarla.</p></div>
<aside id="drawer"><div class="drawer-head"><strong>Conversaciones</strong><button id="close" class="iconbtn">×</button></div><button class="history-item" id="drawerNew">+ Nueva conversación</button><input id="historySearch" type="search" placeholder="Buscar en mis conversaciones" autocomplete="off" style="width:100%;padding:11px;margin-bottom:10px;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:11px"><div id="historySearchStatus" style="font-size:12px;color:var(--muted)"></div><button type="button" class="history-item" id="toggleArchived">Ver archivadas</button><button type="button" class="history-item hidden" id="bulkDelete" style="background:#7a2b39;color:#fff" disabled>Eliminar seleccionadas</button><button type="button" class="history-item" id="selectConversations">Seleccionar conversaciones</button><div id="historyList"></div></aside><aside id="settingsDrawer" aria-label="Opciones"><div class="drawer-head"><strong>Opciones</strong><button id="closeSettings" class="iconbtn" aria-label="Cerrar opciones">×</button></div><div id="usageLine" class="usage-line"></div><button type="button" class="history-item" id="themeToggle">Tema: oscuro</button><label for="ttsVoice" style="display:block;font-size:12px;margin-top:10px;color:var(--muted)">Voz para leer respuestas</label><select id="ttsVoice" style="width:100%;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px;padding:9px"><option value="">Voz predeterminada</option></select><strong>Memoria</strong><label for="projectScope" style="display:block;font-size:12px;margin-top:10px;color:var(--muted)">Proyecto activo (vacío = General)</label><input id="projectScope" maxlength="60" list="projectSuggestions" placeholder="General" autocomplete="off" style="width:100%;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px;padding:9px"><datalist id="projectSuggestions"></datalist><p style="color:var(--muted);font-size:12px">Datos que IAchat recordará entre conversaciones.</p><button class="history-item" id="suggestMemories" type="button">✦ Sugerir recuerdos de este chat</button><div id="memorySuggestions"></div><div id="memoryList"></div><button type="button" class="history-item" id="showAutoMemories">Ver recuerdos automáticos recientes</button><div id="autoMemoryLog"></div><form id="memoryForm"><textarea id="memoryInput" rows="2" maxlength="1000" placeholder="Agregar algo para recordar" style="width:100%;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px;padding:10px" required></textarea><button class="history-item" type="submit">+ Guardar recuerdo</button></form><hr style="border:0;border-top:1px solid var(--edge)"><strong>Notas rápidas</strong><p style="font-size:12px;color:var(--muted);margin:6px 0">Apuntes que no van al chat; insertalos cuando quieras.</p><form id="noteForm"><textarea id="noteInput" rows="2" maxlength="2000" placeholder="Nueva nota rápida" style="width:100%;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px;padding:10px" required></textarea><button class="history-item" type="submit">+ Guardar nota</button></form><div id="noteList"></div><hr style="border:0;border-top:1px solid var(--edge)"><strong>Recordatorios</strong><form id="reminderForm"><input id="reminderInput" maxlength="200" placeholder="Ej. revisar el deploy" required style="width:100%;padding:10px;margin:8px 0;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px"><label for="reminderDue" style="display:block;font-size:12px;color:var(--muted)">Vence (opcional)</label><input id="reminderDue" type="date" style="width:100%;padding:10px;margin:6px 0;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px"><button class="history-item" type="submit">+ Agregar recordatorio</button></form><div id="reminderList"></div><hr style="border:0;border-top:1px solid var(--edge)"><strong>Plantillas</strong><p style="font-size:12px;color:var(--muted);margin:6px 0">Tocá una plantilla para cargar su texto en el mensaje.</p><form id="templateForm"><input id="templateTitle" maxlength="60" placeholder="Título" required style="width:100%;padding:10px;margin:8px 0;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px"><textarea id="templateBody" rows="3" maxlength="2000" placeholder="Texto de la plantilla" required style="width:100%;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px;padding:10px"></textarea><button class="history-item" type="submit">+ Guardar plantilla</button></form><div id="templateList"></div><hr style="border:0;border-top:1px solid var(--edge)"><strong>Instrucciones del proyecto</strong><p style="font-size:12px;color:var(--muted);margin:6px 0">Cómo querés que IAchat responda en el proyecto activo.</p><textarea id="projectInstructions" rows="3" maxlength="2000" placeholder="Ej. respondé en español rioplatense, con pasos numerados" style="width:100%;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px;padding:10px"></textarea><button class="history-item" id="saveProjectInstructions" type="button">Guardar instrucciones</button><div id="accountAdmin" class="hidden"><hr style="border:0;border-top:1px solid var(--edge)"><strong>Administrar cuentas</strong><div id="accountList"></div><form id="accountForm"><input id="newUsername" placeholder="Nuevo usuario" minlength="3" maxlength="32" required style="width:100%;padding:10px;margin:8px 0;background:var(--bg);color:var(--txt);border:1px solid var(--edge)"><input id="newPassword" type="password" minlength="8" placeholder="Contraseña (mínimo 8 caracteres)" required style="width:100%;padding:10px;background:var(--bg);color:var(--txt);border:1px solid var(--edge)"><button class="history-item" type="submit">+ Agregar cuenta</button></form><button type="button" class="history-item" id="showAudit">Ver actividad reciente</button><div id="auditLog"></div></div><hr style="border:0;border-top:1px solid var(--edge)"><strong>Habilidades</strong><p style="font-size:12px;color:var(--muted);margin:6px 0">Recetas que IAchat ejecuta sola cuando pedís algo parecido. Por ejemplo: "pasá esta foto a Excel". También podés pedirlo en el chat: "guardá una habilidad para pasar documentos a PDF".</p><div id="skillList"></div><form id="skillForm"><input id="skillName" maxlength="60" placeholder="Nombre de la habilidad" required style="width:100%;padding:10px;margin:8px 0;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px"><select id="skillPlan" style="width:100%;padding:10px;margin:0 0 8px;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px"></select><textarea id="skillTriggers" rows="3" maxlength="1000" placeholder="Frases que la activan, una por línea" required style="width:100%;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:10px;padding:10px"></textarea><button class="history-item" type="submit">+ Guardar habilidad</button></form><hr style="border:0;border-top:1px solid var(--edge)"><strong>Mis archivos</strong><p style="font-size:12px;color:var(--muted)">Archivos descargables creados o editados con IAchat.</p><button type="button" class="history-item" id="newWorkspaceFile">+ Crear archivo con IA</button><div id="workspaceFiles"></div><button class="history-item" id="exportData" type="button">↓ Exportar mis conversaciones y memoria</button><button class="history-item" id="deleteAccount" type="button" style="color:#ff9da7">Borrar mi cuenta y mis datos</button><button class="history-item" id="logout">Cerrar sesión</button></aside>
<div id="login" class="hidden"><form class="loginbox" id="loginForm"><h2>IAchat</h2><p>Tu espacio privado de conversación.</p><a id="googleLogin" href="/auth/google/start" class="hidden" style="display:block;text-align:center;padding:13px;border-radius:12px;background:#fff;color:#222;font-weight:650;text-decoration:none">Continuar con Google</a><p id="legacyLoginLabel" style="font-size:12px">Acceso con contraseña</p><input id="username" autocomplete="username" value="admin" placeholder="Usuario" required><input id="password" type="password" autocomplete="current-password" placeholder="Contraseña" required><button>Entrar</button><span id="loginError"></span></form></div>
</div>
<div id="toasts" class="toasts" role="status" aria-live="polite"></div>
<script>
var conversationId=null,busy=false,activeUser=null;
var fileMode=false,editFileId=null;
function chooseFileMode(id){fileMode=true;editFileId=id||null;input.placeholder=id?"Indicá cómo modificar el archivo…":"Describí el archivo que querés crear…";document.getElementById("note").textContent=id?"Modo edición de archivo":"Modo creación de archivo (TXT, MD, CSV, JSON, HTML, PDF, DOCX, XLSX)";settingsDrawer.classList.remove("open");input.focus()}
function clearFileMode(){fileMode=false;editFileId=null;input.placeholder="Escribí un mensaje…";document.getElementById("note").textContent="Revisá la información importante antes de usarla."}
function activeProject(){return (document.getElementById('projectScope').value||'').trim().slice(0,60)}
document.getElementById('projectScope').value=localStorage.getItem('iachat.activeProject')||'';
document.getElementById('projectScope').addEventListener('change',function(){localStorage.setItem('iachat.activeProject',activeProject());reset();document.getElementById('historySearch').value='';document.getElementById('historySearchStatus').textContent='';syncHistory().catch(function(){});syncProjectInstructions().catch(function(){});});

var messages=document.getElementById('messages'),input=document.getElementById('input'),drawer=document.getElementById('drawer'),settingsDrawer=document.getElementById('settingsDrawer');
/* Avisos no bloqueantes, tema, borradores por conversación y espera visible. */
function notify(text,options){
 options=options||{};
 var box=document.getElementById('toasts');
 if(!box){window.alert(text);return null}
 var toast=document.createElement('div');toast.className='toast'+(options.kind==='error'?' error':'');
 var body=document.createElement('span');body.style.flex='1';body.textContent=String(text);
 var close=document.createElement('button');close.type='button';close.className='dismiss';close.setAttribute('aria-label','Cerrar aviso');close.textContent='×';
 var timer=null;
 function dismiss(){if(toast.isConnected)toast.remove();if(timer)clearTimeout(timer)}
 close.onclick=dismiss;toast.append(body);
 if(options.action){var act=document.createElement('button');act.type='button';act.textContent=options.action;act.onclick=function(){dismiss();if(typeof options.onAction==='function')options.onAction()};toast.append(act)}
 toast.append(close);box.append(toast);
 if(!options.sticky)timer=setTimeout(dismiss,7000);
 return toast
}
function applyTheme(theme){
 var light=theme==='light';
 if(light)document.documentElement.dataset.theme='light';else document.documentElement.removeAttribute('data-theme');
 try{localStorage.setItem('iachat.theme',light?'light':'dark')}catch(e){}
 var button=document.getElementById('themeToggle');if(button)button.textContent='Tema: '+(light?'claro':'oscuro');
 var meta=document.querySelector('meta[name="theme-color"]');if(meta)meta.content=light?'#f4f6fa':'#10151e';
}
var themeButton=document.getElementById('themeToggle');
if(themeButton)themeButton.onclick=function(){applyTheme(document.documentElement.dataset.theme==='light'?'dark':'light')};
applyTheme(document.documentElement.dataset.theme==='light'?'light':'dark');
function draftKey(){return 'iachat.draft.'+(activeUser||'admin')+'.'+(conversationId||'new')}
function loadDraft(){var value='';try{value=localStorage.getItem(draftKey())||''}catch(e){}input.value=value}
function saveDraft(){try{if(input.value)localStorage.setItem(draftKey(),input.value);else localStorage.removeItem(draftKey())}catch(e){}}
function clearDraft(key){try{localStorage.removeItem(key||draftKey())}catch(e){}}
var draftTimer=null;
input.addEventListener('input',function(){clearTimeout(draftTimer);draftTimer=setTimeout(saveDraft,400)});
input.addEventListener('blur',saveDraft);
window.addEventListener('beforeunload',saveDraft);
function startWaiting(node,labels){
 if(!node)return;
 labels=labels||['Enviando…','Pensando…','Redactando la respuesta…'];
 var started=performance.now(),label=document.createElement('span'),timer=document.createElement('span');
 label.textContent=labels[0];timer.setAttribute('aria-hidden','true');timer.textContent=' 0 s';
 node.replaceChildren(label,timer);
 function paint(){var seconds=(performance.now()-started)/1000;label.textContent=labels[Math.min(labels.length-1,Math.floor(seconds/7))];timer.textContent=' '+seconds.toFixed(0)+' s'}
 if(node._tick)clearInterval(node._tick);node._tick=setInterval(paint,1000)
}
function stopWaiting(node){if(!node)return;if(node._tick){clearInterval(node._tick);node._tick=null}if(node.isConnected)node.remove()}
var activeController=null;
function setBusy(value){busy=value;var stop=document.getElementById('stopSend');if(stop)stop.classList.toggle('hidden',!value);var send=document.querySelector('.send');if(send){send.disabled=value;send.setAttribute('aria-busy',String(value))}}
var stopSendButton=document.getElementById('stopSend');
if(stopSendButton)stopSendButton.onclick=function(){if(activeController)activeController.abort();else notify('No hay una respuesta en curso.')};
var ids=[];try{ids=JSON.parse(localStorage.getItem('iachat.history.'+(activeUser||'admin'))||'[]');if(!Array.isArray(ids))ids=[]}catch(e){ids=[]}
function saveIds(){localStorage.setItem('iachat.history.'+(activeUser||'admin'),JSON.stringify(ids.slice(0,80)))}

/* Markdown is rendered with DOM text nodes, never by injecting model HTML. */
function inlineMd(parent,value){
 var pattern=/(!\[[^\]\n]*\]\(\/api\/images\/[a-f0-9-]{36}\)|\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\((?:https?:\/\/[^\s)]+|\/api\/files\/[a-f0-9-]{36}\/download|\/api\/images\/[a-f0-9-]{36}(?:\?download=1)?|\/api\/audio\/[a-f0-9-]{36}(?:\?download=1)?)\))/g;
 var last=0,match;
 while((match=pattern.exec(value))!==null){
  if(match.index>last)parent.append(document.createTextNode(value.slice(last,match.index)));
  var token=match[0],element;
  if(token.startsWith('![')){
   var imgParts=/^!\[([^\]]*)\]\((\/api\/images\/[a-f0-9-]{36})\)$/.exec(token);
   element=document.createElement('img');element.className='gen-image';element.alt=(imgParts[1]||'').trim()||'Imagen generada';element.src=imgParts[2];element.loading='lazy';
  }
  else if(token.startsWith('**')){element=document.createElement('strong');element.textContent=token.slice(2,-2)}
  else if(token.startsWith('`')){element=document.createElement('code');element.textContent=token.slice(1,-1)}
  else{
   var parts=/^\[([^\]]+)\]\((https?:\/\/[^\s)]+|\/api\/files\/[a-f0-9-]{36}\/download|\/api\/images\/[a-f0-9-]{36}(?:\?download=1)?|\/api\/audio\/[a-f0-9-]{36}(?:\?download=1)?)\)$/.exec(token);
   if(/^\/api\/audio\/[a-f0-9-]{36}$/.test(parts[2])){
    element=document.createElement('audio');element.controls=true;element.preload='none';element.className='gen-audio';element.src=parts[2];element.setAttribute('aria-label',parts[1]);
   }else{
    element=document.createElement('a');element.textContent=parts[1];element.href=parts[2];
    if(parts[2].startsWith('/api/files/')||parts[2].indexOf('?download=1')!==-1)element.setAttribute('download','');
    else{element.target='_blank';element.rel='noopener noreferrer'}
   }
  }
  parent.append(element);last=pattern.lastIndex;
 }
 if(last<value.length)parent.append(document.createTextNode(value.slice(last)));
}
function renderMarkdown(target,value){
 var lines=String(value||'').replace(/\r\n?/g,'\n').split('\n'),index=0;
 var isTableRow=line=>/^\s*\|.*\|\s*$/.test(line);
 var isSeparator=line=>/^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line);
 var cells=line=>line.trim().replace(/^\|/,'').replace(/\|$/,'').split('|').map(x=>x.trim());
 var isList=line=>/^\s*([-*]|\d+\.)\s+/.test(line);
 while(index<lines.length){
  var line=lines[index];
  if(!line.trim()){index++;continue}
  if(line.trim().startsWith('```')){
   var language=line.trim().slice(3).trim(),code=[];
   index++;while(index<lines.length&&!lines[index].trim().startsWith('```'))code.push(lines[index++]);
   if(index<lines.length)index++;
   var pre=document.createElement('pre'),el=document.createElement('code');
   el.textContent=code.join('\n');pre.append(el);target.append(pre);continue;
  }
  if(isTableRow(line)&&index+1<lines.length&&isSeparator(lines[index+1])){
   var table=document.createElement('table'),head=document.createElement('thead'),row=document.createElement('tr');
   cells(line).forEach(value=>{var th=document.createElement('th');inlineMd(th,value);row.append(th)});
   head.append(row);table.append(head);index+=2;var body=document.createElement('tbody');
   while(index<lines.length&&isTableRow(lines[index])){
    var tr=document.createElement('tr');cells(lines[index]).forEach(value=>{var td=document.createElement('td');inlineMd(td,value);tr.append(td)});
    body.append(tr);index++;
   }
   table.append(body);target.append(table);continue;
  }
  var heading=/^\s*(#{1,4})\s+(.+)$/.exec(line);
  if(heading){var h=document.createElement('h'+Math.min(heading[1].length+2,6));inlineMd(h,heading[2]);target.append(h);index++;continue}
  if(isList(line)){
   var ordered=/^\s*\d+\.\s+/.test(line),list=document.createElement(ordered?'ol':'ul');
   while(index<lines.length&&isList(lines[index])===true&&(/^\s*\d+\.\s+/.test(lines[index]))===ordered){
    var li=document.createElement('li');inlineMd(li,lines[index].replace(/^\s*([-*]|\d+\.)\s+/,''));list.append(li);index++;
   }
   target.append(list);continue;
  }
  var paragraph=document.createElement('p'),parts=[line];index++;
  while(index<lines.length&&lines[index].trim()&&!/^\s*#{1,4}\s/.test(lines[index])&&!isList(lines[index])&&!lines[index].trim().startsWith('```')&&!(isTableRow(lines[index])&&index+1<lines.length&&isSeparator(lines[index+1]))){parts.push(lines[index++])}
  inlineMd(paragraph,parts.join('\n'));target.append(paragraph);
 }
}

function add(role,text,error){document.getElementById('empty')?.remove();var e=document.createElement('div');e.className='msg '+role+(error?' error':'');e.dataset.raw=text;if(role==='assistant'&&!error)renderMarkdown(e,text);else e.textContent=text;messages.appendChild(e);messages.scrollTop=messages.scrollHeight;return e}
function addResponseTiming(node,elapsedMs,completedAt){
  var meta=document.createElement('small');meta.className='response-meta';
  var clock=new Intl.DateTimeFormat('es-AR',{timeZone:'America/Argentina/Buenos_Aires',hour:'2-digit',minute:'2-digit',hour12:false}).format(completedAt);
  meta.textContent=clock+' · '+(elapsedMs/1000).toFixed(1).replace('.',',')+' s';
  node.appendChild(meta);
}
function addAssistantMetadata(node,elapsedMs,completedAt){
 var when=completedAt instanceof Date?completedAt:new Date(completedAt);
 if(Number.isFinite(elapsedMs)&&elapsedMs>=0&&!Number.isNaN(when.getTime()))addResponseTiming(node,elapsedMs,when);
}
function addSources(node,sources){
 if(!node||!Array.isArray(sources)||!sources.length)return;
 var box=document.createElement('div');box.className='sources';
 var label=document.createElement('strong');label.textContent='Fuentes:';box.appendChild(label);
 sources.slice(0,3).forEach(function(source){
  if(!source||typeof source.url!=='string'||source.url.indexOf('https://')!==0)return;
  var link=document.createElement('a');link.href=source.url;link.target='_blank';link.rel='noopener noreferrer';link.textContent=(typeof source.title==='string'&&source.title.trim())?source.title.trim():source.url;
  box.appendChild(link)
 });
 if(box.children.length>1)node.appendChild(box)
}
function reset(){clearFileMode();if(window.stopVoiceMode)window.stopVoiceMode();conversationId=null;messages.innerHTML='<div class="empty" id="empty">¿En qué te puedo ayudar?</div>';input.value='';loadDraft();cancelSelection();drawer.classList.remove('open');settingsDrawer.classList.remove('open');}
var searchTimer, searchSequence=0;
document.getElementById('historySearch').addEventListener('input',function(){
 var term=this.value.trim(), sequence=++searchSequence;
 clearTimeout(searchTimer);
 if(term.length<2){document.getElementById('historySearchStatus').textContent='';renderHistory();return}
 document.getElementById('historySearchStatus').textContent='Buscando…';
 searchTimer=setTimeout(async function(){
  try{
   var response=await fetch('/api/conversations/search?q='+encodeURIComponent(term)+'&project='+encodeURIComponent(activeProject()));
   if(!response.ok)throw Error('Error al buscar');
   var data=await response.json(), matches=data.matches||[];
   if(sequence!==searchSequence)return;
   var list=document.getElementById('historyList');list.replaceChildren();
   matches.forEach(function(item){var b=document.createElement('button');b.className='history-item';b.style.whiteSpace='normal';b.textContent=(item.title||'Conversación')+' · '+(item.excerpt||'');b.onclick=function(){openConversation(item.id,item.message_index,term)};list.appendChild(b)});
   document.getElementById('historySearchStatus').textContent=matches.length?(matches.length+' coincidencia'+(matches.length===1?'':'s')):'Sin resultados para esa búsqueda';
  }catch(e){if(sequence===searchSequence)document.getElementById('historySearchStatus').textContent='No se pudo buscar'}
 },280);
});
async function syncMemories(){var r=await fetch('/api/memories');if(!r.ok)return;var d=await r.json();var box=document.getElementById('memoryList');box.replaceChildren();if(!d.memories.length){var empty=document.createElement('p');empty.textContent='Todavía no hay recuerdos guardados.';empty.style.cssText='color:var(--muted);font-size:13px';box.append(empty)}d.memories.forEach(function(item){var el=document.createElement('div');el.style.cssText='padding:8px 0;border-bottom:1px solid var(--edge)';var txt=document.createElement('div');txt.textContent=(item.project?'['+item.project+'] ':'[General] ')+item.content;txt.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px';var controls=document.createElement('div');controls.style.cssText='display:flex;gap:8px';var edit=document.createElement('button');edit.textContent='Editar';edit.style.cssText='background:transparent;color:var(--accent)';edit.onclick=async function(){var value=prompt('Editar recuerdo',item.content);if(value===null||!value.trim())return;var q=await fetch('/api/memories/'+encodeURIComponent(item.id),{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({content:value.trim(),project:item.project||''})});if(q.ok)syncMemories()};var del=document.createElement('button');del.textContent='Borrar';del.style.cssText='background:transparent;color:#ff9da7';del.onclick=async function(){if(!confirm('¿Eliminar este recuerdo?'))return;var q=await fetch('/api/memories/'+encodeURIComponent(item.id),{method:'DELETE'});if(q.ok)syncMemories()};var move=document.createElement('button');move.textContent='Proyecto';move.title='Cambiar proyecto del recuerdo';move.style.cssText='background:transparent;color:var(--accent)';move.onclick=async function(){var value=prompt('Proyecto del recuerdo (dejá vacío para General)',item.project||'');if(value===null)return;value=value.trim();if(value.length>60||!/^[\p{L}\p{N}_ -]*$/u.test(value)){notify('Usá un nombre de hasta 60 caracteres, sin símbolos especiales.');return}var q=await fetch('/api/memories/'+encodeURIComponent(item.id),{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({content:item.content,project:value})});if(q.ok)syncMemories();else notify('No se pudo cambiar el proyecto')};controls.append(edit,move,del);el.append(txt,controls);box.append(el)})}
document.getElementById('showAutoMemories').onclick=async function(){
 var box=document.getElementById('autoMemoryLog');box.replaceChildren();
 try{
  var response=await fetch('/api/memories/automatic-log');
  if(!response.ok)throw Error('No se pudo cargar el registro');
  var events=(await response.json()).events||[];
  if(!events.length){box.textContent='Todavía no hay recuerdos automáticos.';return}
  events.forEach(function(event){
   var item=document.createElement('div');item.style.cssText='padding:8px 0;border-bottom:1px solid var(--edge);font-size:13px';
   var desc=document.createElement('div');desc.textContent=(event.project?'['+event.project+'] ':'[General] ')+event.content+(event.undone?' (deshecho)':'');
   item.append(desc);
   if(!event.undone){
    var undo=document.createElement('button');undo.type='button';undo.textContent='Deshacer';undo.style.cssText='background:transparent;color:var(--accent);padding:7px 0';
    undo.onclick=async function(){
     var result=await fetch('/api/memories/automatic-log/'+encodeURIComponent(event.id)+'/undo',{method:'POST'});
     if(result.ok){await syncMemories();document.getElementById('showAutoMemories').click()}
     else notify('Este recuerdo fue modificado o ya no existe. No se borró nada.');
    };
    item.append(undo)
   }
   box.append(item)
  })
 }catch(e){box.textContent=e.message||'Error al cargar el registro'}
};
document.getElementById('memoryForm').onsubmit=async function(e){e.preventDefault();var field=document.getElementById('memoryInput');var val=field.value.trim();if(!val)return;var r=await fetch('/api/memories',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({content:val,project:activeProject()})});if(r.ok){field.value='';await syncMemories()}else notify('No se pudo guardar el recuerdo')};
document.getElementById('suggestMemories').onclick=async function(){var box=document.getElementById('memorySuggestions');box.replaceChildren();if(!conversationId){box.textContent='Primero abrí una conversación.';return}box.textContent='Analizando conversación mediante Router…';try{var r=await fetch('/api/memories/suggest',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({conversation_id:conversationId,project:activeProject()})});if(r.status===429){syncUsage();throw Error('Alcanzaste el límite diario de mensajes. Se renueva a las 00:00 UTC.')}if(!r.ok)throw Error('No se pudieron generar sugerencias');var data=await r.json();syncUsage().catch(function(){});box.replaceChildren();if(!data.suggestions.length){box.textContent='No encontré nuevos recuerdos para proponer.';return}data.suggestions.forEach(function(item){var wrap=document.createElement('div');wrap.style.cssText='padding:9px;border:1px solid var(--edge);border-radius:10px;margin-bottom:8px';var ta=document.createElement('textarea');ta.value=item;ta.maxLength=250;ta.rows=3;ta.style.cssText='width:100%;background:var(--bg);color:var(--txt);border:1px solid var(--edge);border-radius:8px;padding:6px';var save=document.createElement('button');save.textContent='Guardar recuerdo';save.className='history-item';save.onclick=async function(){var content=ta.value.trim();if(!content)return;var result=await fetch('/api/memories',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({content:content,project:activeProject()})});if(result.ok){wrap.remove();syncMemories()}else notify('No se pudo guardar')};var dismiss=document.createElement('button');dismiss.textContent='Descartar';dismiss.style.cssText='background:transparent;color:var(--muted)';dismiss.onclick=function(){wrap.remove()};wrap.append(ta,save,dismiss);box.append(wrap)})}catch(e){box.textContent=e.message||'Error de sugerencias'}};
function showLogin(){document.getElementById('login').classList.remove('hidden');fetch('/auth/status').then(r=>r.json()).then(d=>{document.getElementById('googleLogin').classList.toggle('hidden',!d.google_enabled);document.getElementById('legacyLoginLabel').textContent=d.google_enabled?'Acceso anterior (contraseña)':'Acceso con contraseña'}).catch(()=>{})}
async function init(){try{var r=await fetch('/auth/status');var d=await r.json();if(!d.authenticated){showLogin();return}activeUser=d.username;activeOidc=!!d.oidc;ids=[];document.getElementById('accountAdmin').classList.toggle('hidden',!d.admin);if(d.admin)await loadAccounts();if(await syncHistory()&&ids.length)await openConversation(ids[0].id);await syncMemories();syncNotes().catch(function(){});syncReminders().catch(function(){});syncTemplates().catch(function(){});syncSkills().catch(function(){});syncProjectInstructions().catch(function(){});loadTtsVoices();syncUsage()}catch(e){showLogin()}}
document.getElementById('loginForm').onsubmit=async function(e){e.preventDefault();var r=await fetch('/auth/login',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({username:document.getElementById('username').value,password:document.getElementById('password').value})});if(r.ok){document.getElementById('password').value='';document.getElementById('login').classList.add('hidden');init()}else document.getElementById('loginError').textContent='Contraseña incorrecta'};
document.getElementById('history').onclick=async function(){settingsDrawer.classList.remove('open');await syncHistory();drawer.classList.toggle('open');if(!drawer.classList.contains('open'))cancelSelection()};
document.getElementById('settings').onclick=async function(){drawer.classList.remove('open');await syncMemories();await syncWorkspaceFiles();await syncNotes();await syncReminders();await syncTemplates();await syncProjectInstructions();syncUsage();settingsDrawer.classList.toggle('open')};
document.getElementById('closeSettings').onclick=function(){settingsDrawer.classList.remove('open')};
document.getElementById('close').onclick=function(){closeHistoryDrawer()};
document.getElementById('new').onclick=reset;document.getElementById('drawerNew').onclick=reset;
document.getElementById('exportData').onclick=async function(){
 try{
  var r=await fetch('/api/export',{cache:'no-store'});
  if(!r.ok)throw Error('No se pudo exportar');
  var blob=await r.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');
  link.href=url;link.download='iachat-export-'+new Date().toISOString().slice(0,10)+'.json';
  document.body.appendChild(link);link.click();link.remove();setTimeout(function(){URL.revokeObjectURL(url)},5000);
 }catch(e){notify(e.message||'Error al exportar')}
};
document.getElementById('logout').onclick=async function(){await fetch('/auth/logout',{method:'POST'});reset();ids=[];activeUser=null;showLogin()};
async function loadAccounts(){var r=await fetch('/api/users');if(!r.ok)return;var data=await r.json();var box=document.getElementById('accountList');box.replaceChildren();data.users.forEach(function(u){var b=document.createElement('button');b.className='history-item';b.textContent=u.username+(u.admin?' (administrador)':'')+' — '+(u.enabled?'Activa':'Desactivada');if(!u.admin)b.onclick=async function(){if(!confirm((u.enabled?'Desactivar ':'Activar ')+u.username+'?'))return;await fetch('/api/users/'+encodeURIComponent(u.username)+'/enabled?enabled='+(!u.enabled),{method:'PUT'});loadAccounts()};else b.disabled=true;box.append(b)})}
document.getElementById('accountForm').onsubmit=async function(e){e.preventDefault();var username=document.getElementById('newUsername').value.trim(),password=document.getElementById('newPassword').value;var r=await fetch('/api/users',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({username:username,password:password})});if(r.ok){this.reset();loadAccounts();notify('Cuenta creada')}else{var d=await r.json();notify(d.detail||'No se pudo crear la cuenta')}};
var fileInput=document.getElementById('attachments'),imageInput=document.getElementById('imageAttachments'),cameraInput=document.getElementById('cameraAttachment'),audioInput=document.getElementById('audioAttachments');
var attachButton=document.querySelector('.attach'),attachMenu=document.getElementById('attachmentMenu');
function closeAttachmentMenu(){attachMenu.hidden=true;attachButton.setAttribute('aria-expanded','false')}
attachButton.onclick=function(){attachMenu.hidden=!attachMenu.hidden;attachButton.setAttribute('aria-expanded',String(!attachMenu.hidden))};
document.getElementById('pickDocuments').onclick=function(){closeAttachmentMenu();fileInput.click()};
document.getElementById("composeFile").onclick=function(){closeAttachmentMenu();chooseFileMode(null)};
document.getElementById("newWorkspaceFile").onclick=function(){chooseFileMode(null)};
document.getElementById('pickImages').onclick=function(){closeAttachmentMenu();imageInput.click()};
document.getElementById('takePhoto').onclick=function(){closeAttachmentMenu();cameraInput.click()};
document.getElementById('pickAudio').onclick=function(){closeAttachmentMenu();audioInput.click()};
document.addEventListener('keydown',function(e){if(e.key==='Escape')closeAttachmentMenu()});
document.addEventListener('click',function(e){if(!attachMenu.hidden&&!attachMenu.contains(e.target)&&!attachButton.contains(e.target))closeAttachmentMenu()});
var selectedFiles=[];
var selectedFileData=new WeakMap();
function cacheSelectedFile(f){
  if(!selectedFileData.has(f)){
    var result=fileBase64(f).then(function(data){return {ok:true,data:data}},function(err){console.warn('IAchat file read failed',f.name,err&&err.name);return {ok:false}});
    selectedFileData.set(f,result);
  }
  return selectedFileData.get(f);
}
function selectedAttachments(){return selectedFiles.slice()}
function showSelectedAttachments(){
  var host=document.getElementById('selectedFiles');host.replaceChildren();
  selectedFiles.forEach(function(f,index){
    var chip=document.createElement('span');chip.className='selected-file';
    var name=document.createElement('span');name.textContent=f.name;
    var remove=document.createElement('button');remove.type='button';remove.textContent='×';
    remove.setAttribute('aria-label','Quitar '+f.name);
    remove.onclick=function(){selectedFiles.splice(index,1);showSelectedAttachments()};
    chip.append(name,remove);host.appendChild(chip);
  });
}
function isAudioFile(f){return /\.(mp3|m4a|mp4|mpeg|mpga|ogg|oga|opus|wav|webm|flac)$/i.test(f.name)}
function maxFileBytes(f){return 8000000}
function addSelectedFiles(e){
  var incoming=Array.from(e.target.files||[]);
  var available=Math.max(0,5-selectedFiles.length);
  if(incoming.length>available){notify('Podés adjuntar como máximo 5 archivos por mensaje.');}
  incoming.slice(0,available).forEach(function(f){
    if(f.size>maxFileBytes(f)){notify('El archivo "'+f.name+'" supera los '+'8 MB'+' permitidos.');return}
    if(selectedFiles.some(function(existing){return existing.name===f.name&&existing.size===f.size&&existing.lastModified===f.lastModified})){return}
    selectedFiles.push(f);cacheSelectedFile(f);
  });
  e.target.value='';showSelectedAttachments();
}
fileInput.onchange=addSelectedFiles;
imageInput.onchange=addSelectedFiles;
audioInput.onchange=addSelectedFiles;
cameraInput.onchange=async function(e){
  var photo=(e.target.files||[])[0];
  e.target.value='';
  if(!photo)return;
  if(selectedFiles.length>=5){notify('Podés adjuntar como máximo 5 archivos por mensaje.');return}
  try{
    var image=await createImageBitmap(photo);
    var scale=Math.min(1,1600/Math.max(image.width,image.height));
    var canvas=document.createElement('canvas');
    canvas.width=Math.max(1,Math.round(image.width*scale));
    canvas.height=Math.max(1,Math.round(image.height*scale));
    var ctx=canvas.getContext('2d');
    if(!ctx)throw Error('canvas_unavailable');
    ctx.drawImage(image,0,0,canvas.width,canvas.height);
    if(image.close)image.close();
    var blob=null;
    for(var quality of [0.85,0.7,0.55,0.4]){
      blob=await new Promise(function(resolve){canvas.toBlob(resolve,'image/jpeg',quality)});
      if(blob&&blob.size<=2000000)break;
    }
    if(!blob||blob.size>2000000)throw Error('image_too_large');
    var filename='foto-'+new Date().toISOString().replace(/[:.]/g,'-')+'.jpg';
    var converted=new File([blob],filename,{type:'image/jpeg',lastModified:Date.now()});
    addSelectedFiles({target:{files:[converted],value:''}});
  }catch(err){
    console.warn('IAchat camera processing failed',err&&err.message);
    notify('No se pudo preparar la foto. Probá adjuntarla desde Imágenes.');
  }
};
var voiceRec=null,voiceChunks=[],voiceStream=null,recordButton=document.getElementById('recordVoice');
if(!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia&&window.MediaRecorder)){recordButton.hidden=true}
async function startVoiceRecording(){
  try{
    voiceStream=await navigator.mediaDevices.getUserMedia({audio:true});
    var mime=window.MediaRecorder.isTypeSupported('audio/webm;codecs=opus')?'audio/webm;codecs=opus':(window.MediaRecorder.isTypeSupported('audio/mp4')?'audio/mp4':'');
    voiceChunks=[];
    var rec=new MediaRecorder(voiceStream,mime?{mimeType:mime}:undefined);
    voiceRec=rec;
    rec.ondataavailable=function(ev){if(ev.data&&ev.data.size)voiceChunks.push(ev.data)};
    rec.onstop=function(){
      var used=rec.mimeType||mime||'audio/webm';
      var ext=used.indexOf('mp4')>=0?'m4a':(used.indexOf('ogg')>=0?'ogg':'webm');
      var blob=new Blob(voiceChunks,{type:used});
      voiceChunks=[];if(voiceStream){voiceStream.getTracks().forEach(function(t){t.stop()});voiceStream=null}
      if(voiceRec===rec)voiceRec=null;
      recordButton.textContent='🎙️ Grabar nota de voz';delete recordButton.dataset.recording;
      if(!blob.size){notify('No se grabó audio.');return}
      if(blob.size>8000000){notify('La nota de voz supera los 8 MB. Grabá una más corta.');return}
      var file=new File([blob],'nota-voz-'+new Date().toISOString().replace(/[:.]/g,'-')+'.'+ext,{type:used});
      addSelectedFiles({target:{files:[file],value:''}});
    };
    rec.start();recordButton.textContent='⏹ Detener grabación';recordButton.dataset.recording='1';
  }catch(err){
    console.warn('IAchat voice recording failed',err&&err.name);
    if(voiceStream){voiceStream.getTracks().forEach(function(t){t.stop()});voiceStream=null}
    voiceRec=null;recordButton.textContent='🎙️ Grabar nota de voz';
    notify('No se pudo usar el micrófono. Revisá el permiso del navegador o adjuntá un archivo de audio.');
  }
}
recordButton.onclick=function(){closeAttachmentMenu();if(voiceRec){if(voiceRec.state!=='inactive')voiceRec.stop()}else startVoiceRecording()};
function fileBase64(f){return new Promise(function(resolve,reject){var rd=new FileReader();rd.onload=function(){var data=String(rd.result||'').split(',')[1];if(data)resolve(data);else reject(new Error('empty_file_data'))};rd.onerror=function(){reject(rd.error||new Error('file_read_error'))};rd.onabort=function(){reject(new Error('file_read_aborted'))};try{rd.readAsDataURL(f)}catch(err){reject(err)}})}


async function syncWorkspaceFiles(){
 var box=document.getElementById('workspaceFiles');box.replaceChildren();
 var r=await fetch('/api/files',{cache:'no-store'});if(!r.ok)return;
 var data=await r.json();
 if(!data.files.length){box.textContent='Todavía no hay archivos.';return}
 data.files.forEach(function(file){
  var wrap=document.createElement('div');wrap.style.cssText='display:flex;gap:7px;align-items:center;flex-wrap:wrap;margin:6px 0';
  var link=document.createElement('a');link.href='/api/files/'+encodeURIComponent(file.id)+'/download';link.textContent='↓ '+file.name;link.setAttribute('download',file.name);link.style.cssText='color:var(--accent);flex:1;overflow-wrap:anywhere';
  var edit=document.createElement('button');edit.textContent='Editar';edit.onclick=function(){chooseFileMode(file.id)};
  var del=document.createElement('button');del.textContent='×';del.setAttribute('aria-label','Borrar '+file.name);del.onclick=async function(){
   if(!confirm('¿Eliminar '+file.name+'?'))return;
   var q=await fetch('/api/files/'+encodeURIComponent(file.id),{method:'DELETE'});if(q.ok)syncWorkspaceFiles()
  };
  wrap.append(link,edit,del);box.append(wrap);
 })
}
async function submitFileMode(text){
 var payload={instruction:text};if(editFileId)payload.file_id=editFileId;
 var sent=add('user',text);input.value='';var draftToClear=draftKey();
 var waiting=add('assistant','Generando archivo…');startWaiting(waiting,['Generando archivo…']);
 try{
  activeController=new AbortController();var r=await fetch('/api/files/generate',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(payload),signal:activeController.signal});activeController=null;
     var d=await r.json();stopWaiting(waiting);
   if(!r.ok){if(sent.isConnected)sent.remove();if(!input.value.trim())input.value=text;if(r.status===429){syncUsage();notify('Alcanzaste el límite diario de mensajes. Se renueva a las 00:00 UTC; los archivos generados y las sugerencias de memoria también cuentan.');return}notify('No se generó el archivo: '+(d.detail||'error HTTP '+r.status));if(r.status===401)showLogin();return}
     var node=add('assistant','Archivo listo: ');
  var link=document.createElement('a');link.href='/api/files/'+encodeURIComponent(d.id)+'/download';link.textContent='↓ '+d.name;link.setAttribute('download',d.name);link.style.color='var(--accent)';node.append(link);
     input.value='';clearDraft(draftToClear);clearFileMode();syncWorkspaceFiles().catch(function(){});syncUsage().catch(function(){});
 }catch(err){activeController=null;stopWaiting(waiting);if(sent.isConnected)sent.remove();if(!input.value.trim())input.value=text;if(err&&err.name==='AbortError')notify('Generación cancelada.');else notify('No se pudo generar el archivo. Podés reintentar.')}
}

function providerFailureText(detail){
 var attachmentErrors={unsupported_attachment_type:'ese formato de archivo no se puede leer. Probá con PDF, Word, Excel, PowerPoint, EPUB, ODT, RTF, texto o imágenes.',attachment_too_large:'el archivo supera el tamaño máximo permitido.',office_document_too_large:'el documento es demasiado grande.',encrypted_office_document:'el documento está protegido con contraseña.',office_document_unreadable:'no se pudo leer el documento; puede estar dañado o protegido.',pdf_too_many_pages:'el PDF tiene demasiadas páginas.',pdf_text_unreadable:'no se pudo leer el texto del PDF.',text_file_not_utf8:'el archivo de texto no está en UTF-8. Guardalo como UTF-8 e intentá de nuevo.',attachment_contains_no_text:'el archivo no contiene texto que se pueda leer.',too_many_attachments:'podés adjuntar hasta tres documentos por mensaje.',image_too_large:'la imagen supera los 2 MB.',unsupported_image_type:'formato de imagen no admitido; usá JPG, PNG o WebP.',image_signature_invalid:'el archivo no es una imagen válida.',too_many_audio_attachments:'podés adjuntar hasta tres audios por mensaje.',unsupported_audio_type:'formato de audio no admitido.',audio_too_large:'el audio supera los 8 MB.',audio_empty:'el audio está vacío.',audio_signature_invalid:'el archivo no es un audio válido.'};
 if(attachmentErrors[detail])return attachmentErrors[detail];
 var codes=['router_failed','providers_failed','providers_unavailable','router_unavailable','router_invalid_response'];
 if(detail==='router_failed_echo')return 'el Router devolvió tu mensaje repetido en lugar de una respuesta, aun después de reintentar';
 if(detail.indexOf('router_failed_')===0)return 'el Router no pudo usar un proveedor ('+detail.slice(13).replace(/_/g,' ')+')';
 if(codes.indexOf(detail)>=0||detail.indexOf('router_transport_')===0||detail.indexOf('router_http_')===0)return 'el proveedor de IA no respondió';
 return detail
}
function parseChatEvents(block,onEvent){
 var lines=block.split('\n').filter(function(line){return line.indexOf('data:')===0});
 if(!lines.length)return;
 var payload=lines.map(function(line){return line.slice(5).trim()}).join('\n');
 try{onEvent(JSON.parse(payload))}catch(e){}
}
async function readChatEvents(response,onEvent){
 if(!response.body||!response.body.getReader){parseChatEvents(await response.text(),onEvent);return}
 var reader=response.body.getReader(),decoder=new TextDecoder(),buffer='';
 while(true){
  var chunk=await reader.read();
  if(chunk.done)break;
  buffer+=decoder.decode(chunk.value,{stream:true});
  var cut;
  while((cut=buffer.indexOf('\n\n'))>=0){parseChatEvents(buffer.slice(0,cut),onEvent);buffer=buffer.slice(cut+2)}
 }
 if(buffer.trim())parseChatEvents(buffer,onEvent);
}
/* One chat request. Router can send the answer in pieces; when it does, the
   pieces are a preview and the final answer replaces it. */
async function postChat(payload,signal,onPreview){
 var response=await fetch('/api/chat/stream',{method:'POST',headers:{'content-type':'application/json','accept':'text/event-stream'},body:JSON.stringify(payload),signal:signal});
 if((response.headers.get('content-type')||'').indexOf('text/event-stream')<0){
  var body=await response.text(),data;
  try{data=JSON.parse(body)}catch(e){data={detail:'El servidor respondió con un error no válido.'}}
  return {ok:response.ok,status:response.status,data:data}
 }
 var done=null,failure=null,preview='';
 await readChatEvents(response,function(event){
  if(!event||typeof event!=='object')return;
  if(typeof event.delta==='string'){preview+=event.delta;if(onPreview)onPreview(preview);return}
  if(event.done)done=event;
  else if(event.error)failure=event;
 });
 if(done)return {ok:true,status:200,data:done}
 return {ok:false,status:(failure&&Number(failure.status))||502,data:{detail:(failure&&failure.error)?String(failure.error):'stream_failed'}}
}
document.getElementById('form').onsubmit=async function(e){e.preventDefault();if(busy)return;var text=input.value.trim(),files=selectedAttachments();if(fileMode){if(!text)return;if(files.length){notify('Quitá los adjuntos antes de generar un archivo.');return}setBusy(true);try{await submitFileMode(text)}finally{setBusy(false)}return}if(!text&&!files.length)return;if(files.length>5){notify('Podés adjuntar como máximo 5 archivos.');return}
var oversized=files.find(f=>f.size>maxFileBytes(f));
if(oversized){notify('El archivo "'+oversized.name+'" pesa '+(oversized.size/1000000).toFixed(2)+' MB. El máximo es '+(isAudioFile(oversized)?'8 MB':'2 MB')+' por archivo.');return}
var requestStartedAt=performance.now();setBusy(true);activeController=new AbortController();var sent=add('user',text);var draftToClear=draftKey();input.value='';var waiting=add('assistant','Enviando…');startWaiting(waiting);var requestSent=false;var payload={text:text,project:activeProject()};if(conversationId)payload.conversation_id=conversationId;
var stage='reading_files';var accepted=false;try{payload.attachments=await Promise.all(files.map(async function(f){
  var cached=await cacheSelectedFile(f);
  if(!cached.ok)throw new Error('file_read_failed_reselect');
  return {name:f.name,content_base64:cached.data};
}));stage='sending_request';payload.attachments.forEach(function(a,i){var f=files[i],ext=f.name.toLowerCase();if(/\.(jpg|jpeg|png|webp)$/.test(ext)){var preview=document.createElement('img');preview.className='sent-image';preview.alt='Imagen adjunta: '+f.name;preview.src='data:'+(ext.endsWith('.png')?'image/png':ext.endsWith('.webp')?'image/webp':'image/jpeg')+';base64,'+a.content_base64;sent.appendChild(preview)}else{var note=document.createElement('div');note.className='sent-file';note.textContent=(isAudioFile(f)?'🎤 ':'📄 ')+f.name;sent.appendChild(note)}});if(activeController&&activeController.signal.aborted)throw new DOMException('Aborted','AbortError');requestSent=true;var previewNode=null;var result=await postChat(payload,activeController.signal,function(partial){if(!previewNode){stopWaiting(waiting);previewNode=add('assistant','')}previewNode.dataset.raw=partial;previewNode.replaceChildren();renderMarkdown(previewNode,partial);messages.scrollTop=messages.scrollHeight});activeController=null;var r={ok:result.ok,status:result.status},d=result.data;stopWaiting(waiting);if(!r.ok){if(previewNode&&previewNode.isConnected)previewNode.remove();if(sent.isConnected)sent.remove();if(!input.value.trim())input.value=text;var detail=typeof d.detail==='string'?d.detail:'No se pudo procesar el adjunto';if(r.status===429&&detail==='daily_limit_reached'){syncUsage();notify('Alcanzaste el límite diario de mensajes. Se renueva a las 00:00 UTC; podés pedirle al administrador que lo amplíe.');return}notify('No se envió el mensaje (HTTP '+r.status+'): '+providerFailureText(detail)+'. Podés reintentar.');if(r.status===401)showLogin();return}if(!d||typeof d.answer!=='string'||!d.conversation_id){if(previewNode&&previewNode.isConnected)previewNode.remove();if(sent.isConnected)sent.remove();if(!input.value.trim())input.value=text;notify('El servidor devolvió una respuesta incompleta. Conservamos tu mensaje para reintentar.');return}accepted=true;selectedFiles=[];fileInput.value='';imageInput.value='';audioInput.value='';showSelectedAttachments();conversationId=d.conversation_id;clearDraft(draftToClear);ids=ids.filter(function(x){return x.id!==conversationId});ids.unshift({id:conversationId,title:text.slice(0,55),project:activeProject()});saveIds();syncHistory().catch(function(){});var responseNode=previewNode||add('assistant',d.answer);if(previewNode){previewNode.dataset.raw=d.answer;previewNode.replaceChildren();renderMarkdown(previewNode,d.answer);messages.scrollTop=messages.scrollHeight}
var lastMessage=Array.isArray(d.history)?d.history[d.history.length-1]:{};
addAssistantMetadata(responseNode,
 Number.isFinite(lastMessage.elapsed_ms)?lastMessage.elapsed_ms:performance.now()-requestStartedAt,
 lastMessage.completed_at||new Date().toISOString());addSources(responseNode,d.web_sources||[]);refreshMessageActions();syncUsage().catch(function(){})}
catch(err){
 activeController=null;stopWaiting(waiting);
 if(err&&err.name==='AbortError'){
  if(requestSent){notify('Envío detenido. Revisá la conversación: si llegó a guardarse, el mensaje y su respuesta aparecen al recargar.',{action:'Recargar',onAction:function(){if(conversationId)openConversation(conversationId);else syncHistory().catch(function(){})}})}
  else{if(sent.isConnected)sent.remove();if(!input.value.trim())input.value=text;notify('Envío cancelado.')}
  return
 }
 if(!accepted&&sent.isConnected)sent.remove();if(!accepted&&!input.value.trim())input.value=text;if(accepted){console.error('IAchat display failure after successful send',err);notify('El mensaje se envió, pero hubo un problema al actualizar la pantalla. Recargá la conversación antes de reintentar para evitar duplicados.');return}var reason=err&&err.name==='TypeError'?'No se pudo completar la solicitud HTTP. Puede ser un problema de conexión, proxy o límite de carga.':err&&err.name==='AbortError'?'La solicitud fue interrumpida.':'Error inesperado al preparar o enviar el mensaje.';console.error('IAchat upload failure',stage,err);notify((stage==='reading_files'?'No se pudo leer el archivo. Quitá el adjunto y volvé a seleccionarlo desde Imágenes o Documentos. ':reason)+' El texto sigue disponible para reintentar.')}finally{setBusy(false)}};
input.addEventListener('keydown',function(e){if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();document.getElementById('form').requestSubmit()}});
/* --- Controles de conversación, mensajes, cuota y cuenta --- */
var showArchived=false,activeOidc=false;
async function syncHistory(){
 var r=await fetch('/api/conversations?project='+encodeURIComponent(activeProject())+'&archived='+(showArchived?'1':'0'));
 if(r.status===401){showLogin();return false}
 if(!r.ok)throw Error('No se pudo cargar el historial');
 var d=await r.json();ids=d.conversations||[];saveIds();renderHistory();return true
}
var selecting=false,selectedIds=new Set();
function updateBulkBar(){
 var del=document.getElementById('bulkDelete'),pick=document.getElementById('selectConversations');
 if(!del||!pick)return;
 del.classList.toggle('hidden',!selecting);del.disabled=!selectedIds.size;
 del.textContent='Eliminar seleccionadas'+(selectedIds.size?' ('+selectedIds.size+')':'');
 pick.textContent=selecting?'Cancelar selección':'Seleccionar conversaciones'
}
function cancelSelection(){if(!selecting&&!selectedIds.size)return;selecting=false;selectedIds.clear();updateBulkBar();renderHistory()}
function setSelecting(value){selecting=!!value;if(!selecting)selectedIds.clear();updateBulkBar();renderHistory()}
function closeHistoryDrawer(){drawer.classList.remove('open');cancelSelection()}
async function deleteSelectedConversations(){
 var chosen=Array.from(selectedIds);if(!chosen.length)return;
 if(!confirm('¿Borrar '+chosen.length+(chosen.length===1?' conversación seleccionada?':' conversaciones seleccionadas?')))return;
 var failed=0;
 for(var i=0;i<chosen.length;i++){
  var r=await fetch('/api/conversations/'+encodeURIComponent(chosen[i]),{method:'DELETE'});
  if(r.ok){if(conversationId===chosen[i])reset()}else failed++
 }
 if(failed)notify('No se pudieron borrar '+failed+' de '+chosen.length+' conversaciones');
 setSelecting(false);await syncHistory()
}
function renderHistory(){
 var list=document.getElementById('historyList');list.replaceChildren();
 var present=new Set(ids.map(function(item){return item.id}));
 Array.from(selectedIds).forEach(function(id){if(!present.has(id))selectedIds.delete(id)});
 updateBulkBar();
 ids.forEach(function(item){
  var wrap=document.createElement('div');wrap.style.cssText='display:flex;align-items:center;gap:4px';
  if(selecting){
   var row=document.createElement('label');row.className='history-item';row.style.cssText='flex:1;display:flex;align-items:center;gap:8px;margin:0;cursor:pointer';
   var cb=document.createElement('input');cb.type='checkbox';cb.checked=selectedIds.has(item.id);cb.setAttribute('aria-label','Seleccionar '+(item.title||'la conversación'));
   cb.onchange=function(){if(cb.checked)selectedIds.add(item.id);else selectedIds.delete(item.id);updateBulkBar()};
   var name=document.createElement('span');name.style.cssText='overflow:hidden;text-overflow:ellipsis';name.textContent=item.title||'Conversación';
   row.append(cb,name);wrap.append(row);list.appendChild(wrap);return
  }
  var b=document.createElement('button');b.className='history-item';b.style.flex='1';
  if(item.pinned){var pin=document.createElement('span');pin.className='pin';pin.textContent='📌';b.append(pin)}
  var label=document.createElement('span');label.textContent=item.title||'Conversación';b.append(label);
  b.onclick=function(){openConversation(item.id)};
  var more=document.createElement('button');more.type='button';more.textContent='⋯';
  more.title='Opciones de la conversación';more.setAttribute('aria-label','Opciones de '+(item.title||'la conversación'));
  more.style.cssText='background:transparent;padding:10px';
  more.onclick=function(e){e.stopPropagation();openConvMenu(item,more)};
  wrap.append(b,more);list.appendChild(wrap)
 })
}
document.getElementById('selectConversations').onclick=function(){setSelecting(!selecting)};
document.getElementById('bulkDelete').onclick=deleteSelectedConversations;
document.addEventListener('pointerdown',function(e){
 var historyBtn=document.getElementById('history'),settingsBtn=document.getElementById('settings');
 if(drawer.classList.contains('open')&&!drawer.contains(e.target)&&!(historyBtn&&historyBtn.contains(e.target)))closeHistoryDrawer();
 if(settingsDrawer.classList.contains('open')&&!settingsDrawer.contains(e.target)&&!(settingsBtn&&settingsBtn.contains(e.target)))settingsDrawer.classList.remove('open')
});
async function openConversation(id,highlightIndex,term){
 try{
  var r=await fetch('/api/conversations/'+encodeURIComponent(id));
  if(r.status===401){showLogin();return}
  if(!r.ok)throw Error('No se pudo recuperar la conversación');
  var d=await r.json();conversationId=id;messages.replaceChildren();
  if(!d.history.length)reset();else d.history.forEach(function(m){var node=add(m.role,m.content);if(m.role==='assistant'){addAssistantMetadata(node,m.elapsed_ms,m.completed_at);addSources(node,m.web_sources||[])}});
  refreshMessageActions();drawer.classList.remove('open');loadDraft();
  if(Number.isInteger(highlightIndex))highlightMessage(highlightIndex)
 }catch(e){add('assistant',String(e.message||e),true)}
}
function highlightMessage(index){
 var node=messages.children[index];
 if(!node||!node.classList)return;
 node.classList.add('highlight');node.scrollIntoView({block:'center'});
 setTimeout(function(){node.classList.remove('highlight')},2600)
}
function closeConvMenu(){var menu=document.getElementById('convMenu');if(menu)menu.remove();document.removeEventListener('click',convMenuOutside,false)}
function convMenuOutside(e){var menu=document.getElementById('convMenu');if(menu&&!menu.contains(e.target))closeConvMenu()}
function menuButton(menu,label,action,danger){
 var b=document.createElement('button');b.type='button';b.textContent=label;
 if(danger)b.style.color='#ff9da7';
 b.onclick=function(){closeConvMenu();action()};menu.append(b)
}
function openConvMenu(item,anchor){
 closeConvMenu();
 var menu=document.createElement('div');menu.id='convMenu';menu.className='conv-menu';document.body.append(menu);
 menuButton(menu,'Renombrar',function(){renameConversation(item)});
 menuButton(menu,item.pinned?'Soltar':'Fijar arriba',function(){setConversationFlag(item,'pinned',!item.pinned)});
 menuButton(menu,item.archived?'Desarchivar':'Archivar',function(){setConversationFlag(item,'archived',!item.archived)});
 menuButton(menu,'Compartir enlace…',function(){manageShare(item)});
 menuButton(menu,'Exportar PDF',function(){exportConversation(item,'pdf')});
 menuButton(menu,'Exportar Markdown',function(){exportConversation(item,'md')});
 menuButton(menu,'Mover a proyecto…',function(){moveConversation(item)});
 menuButton(menu,'Borrar',function(){removeConversation(item)},true);
 var rect=anchor.getBoundingClientRect(),top=rect.bottom+4;
 if(top+menu.offsetHeight>window.innerHeight-8)top=Math.max(8,rect.top-menu.offsetHeight-4);
 menu.style.top=top+'px';
 menu.style.left=Math.max(8,Math.min(rect.left,window.innerWidth-menu.offsetWidth-8))+'px';
 setTimeout(function(){document.addEventListener('click',convMenuOutside,false)},0)
}
function renameConversation(item){
 var value=prompt('Nuevo título (máximo 80 caracteres)',item.title||'');
 if(value===null)return;value=value.trim();
 if(!value)return;
 if(value.length>80){notify('El título no puede superar 80 caracteres');return}
 fetch('/api/conversations/'+encodeURIComponent(item.id)+'/title',{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({title:value})}).then(function(r){if(r.ok)syncHistory();else notify('No se pudo renombrar la conversación')})
}
async function setConversationFlag(item,flag,value){
 var r=await fetch('/api/conversations/'+encodeURIComponent(item.id)+'/'+flag+'?value='+(value?'true':'false'),{method:'PUT'});
 if(!r.ok){notify('No se pudo actualizar la conversación');return}
 if(flag==='archived'&&value&&conversationId===item.id&&!showArchived)reset();
 await syncHistory()
}
function exportConversation(item,fmt){
 var link=document.createElement('a');link.href='/api/conversations/'+encodeURIComponent(item.id)+'/export?format='+fmt;
 link.rel='noopener';document.body.append(link);link.click();link.remove()
}
async function removeConversation(item){
 if(!confirm('¿Borrar esta conversación?'))return;
 var r=await fetch('/api/conversations/'+encodeURIComponent(item.id),{method:'DELETE'});
 if(r.ok){if(conversationId===item.id)reset();await syncHistory()}else notify('No se pudo borrar la conversación')
}
function moveConversation(item){
 var value=prompt('Mover a proyecto (vacío = General)',item.project||'');
 if(value===null)return;value=value.trim();
 if(value.length>60||value.indexOf('\n')>=0){notify('Nombre de proyecto no válido');return}
 fetch('/api/conversations/'+encodeURIComponent(item.id)+'/project',{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({project:value})}).then(function(r){if(r.ok)syncHistory();else notify('No se pudo mover la conversación')})
}
async function manageShare(item){
 try{
  var listed=await (await fetch('/api/conversations/'+encodeURIComponent(item.id)+'/shares')).json();
  var active=listed.shares||[];
  if(active.length){
   var when=new Date(active[0].expires_at*1000).toLocaleString();
   if(!confirm('Hay un enlace activo que vence el '+when+'. ¿Querés revocarlo?'))return;
   var revoked=await fetch('/api/shares/'+encodeURIComponent(active[0].token),{method:'DELETE'});
   if(revoked.ok)notify('Enlace revocado');else notify('No se pudo revocar el enlace');
   return
  }
  var days=prompt('Días de validez del enlace de sólo lectura (1 a 30)','7');
  if(days===null)return;days=parseInt(days,10);
  if(!(days>=1&&days<=30)){notify('Usá un número entre 1 y 30');return}
  var r=await fetch('/api/conversations/'+encodeURIComponent(item.id)+'/share',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({days:days})});
  if(!r.ok){notify('No se pudo crear el enlace');return}
  var data=await r.json(),url=location.origin+'/share/'+data.token;
  try{await navigator.clipboard.writeText(url)}catch(e){}
  prompt('Enlace de sólo lectura (copiado al portapapeles):',url)
 }catch(e){notify('No se pudo gestionar el enlace')}
}
function copyText(text){
 if(navigator.clipboard&&navigator.clipboard.writeText)return navigator.clipboard.writeText(text).catch(function(){});
 var area=document.createElement('textarea');area.value=text;area.style.cssText='position:fixed;left:-9999px';
 document.body.append(area);area.select();try{document.execCommand('copy')}catch(e){}area.remove();return Promise.resolve()
}
function addAction(node,label,action){
 var bar=node.querySelector('.msg-actions');
 if(!bar){bar=document.createElement('div');bar.className='msg-actions';node.append(bar)}
 var button=document.createElement('button');button.type='button';button.textContent=label;button.onclick=action;bar.append(button)
}
function looksUnfinished(text){var body=String(text||'').trim();if(!body)return false;return !/[.!?…»:;)\]`"']$/.test(body)&&/[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]$/.test(body)}
function continueAnswer(){if(busy)return;input.value='Continuá tu respuesta anterior exactamente donde quedó, sin repetir lo ya escrito ni agregar preámbulo, y cerrando la frase.';input.focus();document.getElementById('form').requestSubmit()}
function refreshMessageActions(){
 Array.from(messages.querySelectorAll('.msg-actions')).forEach(function(n){n.remove()});
 var nodes=Array.from(messages.querySelectorAll('.msg'));
 nodes.forEach(function(node){
  if(!node.classList.contains('assistant')||!node.dataset.raw)return;
  var index=nodes.indexOf(node);
  addAction(node,'Copiar',function(){copyText(node.dataset.raw);var self=this;self.textContent='Copiado';setTimeout(function(){self.textContent='Copiar'},1400)})
  addAction(node,speakingNode===node?'Detener':'Escuchar',function(){
   if(speakingNode===node){stopSpeaking();return}
   speak(node)
  })
  addAction(node,'Compartir',function(){shareMessage(index)})
 });
 var last=nodes[nodes.length-1];
 if(last&&last.classList.contains('assistant')){
  if(looksUnfinished(last.dataset.raw))addAction(last,'Continuar',continueAnswer);
  addAction(last,'Regenerar',function(){regenerateLast(last)});
  for(var i=nodes.length-2;i>=0;i--){
   if(nodes[i].classList.contains('user')&&nodes[i].dataset.raw){var userNode=nodes[i];addAction(userNode,'Editar y reenviar',function(){editLastUser(userNode)});break}
  }
 }
}
async function regenerateLast(node){
 if(busy||!conversationId)return;
 busy=true;var previous=node.dataset.raw||'';node.classList.add('waiting');node.replaceChildren();node.textContent='Regenerando…';
 try{
  var r=await fetch('/api/chat',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({conversation_id:conversationId,regenerate:true,project:activeProject()})});
  var d=await r.json();
  if(!r.ok)throw Error(r.status===429?'Límite diario alcanzado':(d.detail||'No se pudo regenerar'));
  node.classList.remove('waiting');node.dataset.raw=d.answer;node.replaceChildren();renderMarkdown(node,d.answer);
  var last=Array.isArray(d.history)?d.history[d.history.length-1]:{};
  addAssistantMetadata(node,last.elapsed_ms,last.completed_at);
  refreshMessageActions();syncUsage().catch(function(){})
 }catch(err){
  node.classList.remove('waiting');node.dataset.raw=previous;node.replaceChildren();renderMarkdown(node,previous);refreshMessageActions();
  notify(err.message||'No se pudo regenerar')
 }finally{busy=false}
}
async function editLastUser(node){
 if(busy||!conversationId)return;
 var current=node.dataset.raw||'';
 var value=prompt('Editar el último mensaje. También se reemplazará su respuesta.',current);
 if(value===null)return;value=value.trim();
 if(!value||value===current)return;
 busy=true;
 try{
  var r=await fetch('/api/chat',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({conversation_id:conversationId,edit_last:true,text:value,project:activeProject()})});
  var d=await r.json();
  if(!r.ok)throw Error(r.status===429?'Límite diario alcanzado':(d.detail||'No se pudo editar'));
  await openConversation(conversationId);syncHistory().catch(function(){});syncUsage()
 }catch(err){notify(err.message||'No se pudo editar')}finally{busy=false}
}
async function syncUsage(){
 try{
  var r=await fetch('/api/usage');if(!r.ok)return;
  var d=await r.json(),line=document.getElementById('usageLine');if(!line)return;
  if(d.limit)line.textContent='Turnos hoy: '+d.used+' de '+d.limit+(d.remaining===0?' · límite alcanzado':'');
  else line.textContent='Turnos hoy: '+d.used+' · sin límite diario'
 }catch(e){}
}
document.getElementById('toggleArchived').onclick=function(){
 showArchived=!showArchived;
 this.textContent=showArchived?'Ver activas':'Ver archivadas';
 syncHistory().catch(function(){})
};
document.getElementById('showAudit').onclick=async function(){
 var box=document.getElementById('auditLog');box.textContent='Cargando…';
 try{
  var r=await fetch('/api/audit?limit=50');
  if(!r.ok)throw Error('No se pudo leer la actividad');
  var events=(await r.json()).events||[];box.replaceChildren();
  if(!events.length){box.textContent='Sin actividad registrada.';return}
  events.forEach(function(event){
   var row=document.createElement('div');row.style.cssText='font-size:12px;padding:6px 0;border-bottom:1px solid var(--edge)';
   var when=event.created_at?new Date(event.created_at*1000).toLocaleString():'';
   row.textContent=when+' · '+event.owner+' · '+event.action+(event.detail?' · '+event.detail:'');
   box.append(row)
  })
 }catch(e){box.textContent=e.message||'Error al cargar la actividad'}
};
document.getElementById('deleteAccount').onclick=async function(){
 var value=prompt('Esto borra TODAS tus conversaciones, recuerdos, archivos y tu cuenta. Escribí tu usuario para confirmar:');
 if(value===null)return;
 if(value.trim().toLowerCase()!==String(activeUser||'').toLowerCase()){notify('El nombre no coincide. No se borró nada.');return}
 var password='';
 if(!activeOidc){password=prompt('Contraseña actual')||'';if(!password)return}
 if(!confirm('Última confirmación: la cuenta y sus datos se eliminarán definitivamente.'))return;
 var r=await fetch('/api/account/delete',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({confirm:value.trim(),password:password})});
 if(r.ok){notify('Tu cuenta y tus datos fueron eliminados.');window.location.reload();return}
 var d={};try{d=await r.json()}catch(e){}
 notify(d.detail||'No se pudo borrar la cuenta')
};
/* --- Notas rápidas, recordatorios, plantillas, dictado y lectura en voz alta --- */
function localISODate(d){var pad=function(n){return (n<10?'0':'')+n};return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate())}
function drawerHint(text){var p=document.createElement('p');p.style.cssText='font-size:12px;color:var(--muted);margin:6px 0';p.textContent=text;return p}
async function syncNotes(){
 var box=document.getElementById('noteList');if(!box)return;box.replaceChildren();
 var r=await fetch('/api/notes',{cache:'no-store'});if(!r.ok)return;
 var notes=(await r.json()).notes||[];
 if(!notes.length){box.append(drawerHint('Todavía no hay notas rápidas.'));return}
 notes.forEach(function(note){
  var item=document.createElement('div');item.style.cssText='padding:8px 0;border-bottom:1px solid var(--edge);font-size:13px';
  var text=document.createElement('div');text.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere';text.textContent=note.content;
  var controls=document.createElement('div');controls.style.cssText='display:flex;gap:9px;margin-top:4px';
  var use=document.createElement('button');use.type='button';use.textContent='Usar en el mensaje';use.style.cssText='background:transparent;color:var(--accent)';
  use.onclick=function(){input.value=note.content;input.focus();settingsDrawer.classList.remove('open')};
  var edit=document.createElement('button');edit.type='button';edit.textContent='Editar';edit.style.cssText='background:transparent;color:var(--accent)';
  edit.onclick=async function(){var value=prompt('Editar nota',note.content);if(value===null||!value.trim())return;var q=await fetch('/api/notes/'+encodeURIComponent(note.id),{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({content:value.trim()})});if(q.ok)syncNotes();else notify('No se pudo guardar la nota')};
  var del=document.createElement('button');del.type='button';del.textContent='Borrar';del.style.cssText='background:transparent;color:#ff9da7';
  del.onclick=async function(){if(!confirm('¿Borrar esta nota?'))return;var q=await fetch('/api/notes/'+encodeURIComponent(note.id),{method:'DELETE'});if(q.ok)syncNotes();else notify('No se pudo borrar la nota')};
  controls.append(use,edit,del);item.append(text,controls);box.append(item)
 })
}
document.getElementById('noteForm').onsubmit=async function(e){
 e.preventDefault();var field=document.getElementById('noteInput'),value=field.value.trim();if(!value)return;
 var r=await fetch('/api/notes',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({content:value})});
 if(r.ok){field.value='';await syncNotes()}else notify('No se pudo guardar la nota')
};
async function syncReminders(){
 var box=document.getElementById('reminderList');if(!box)return;box.replaceChildren();
 var r=await fetch('/api/reminders',{cache:'no-store'});if(!r.ok)return;
 var reminders=(await r.json()).reminders||[],today=localISODate(new Date()),pending=0;
 if(!reminders.length)box.append(drawerHint('Todavía no hay recordatorios.'));
 reminders.forEach(function(reminder){
  var late=!reminder.done&&!!reminder.due&&reminder.due<=today;if(late)pending+=1;
  var item=document.createElement('div');item.style.cssText='padding:8px 0;border-bottom:1px solid var(--edge);font-size:13px';
  var text=document.createElement('div');text.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere';
  text.textContent=(reminder.done?'✓ ':'')+reminder.content+(reminder.due?' · vence '+reminder.due:'');
  if(reminder.done)text.style.color='var(--muted)';else if(late)text.style.color='#ffb3ba';
  var controls=document.createElement('div');controls.style.cssText='display:flex;gap:9px;margin-top:4px';
  var toggle=document.createElement('button');toggle.type='button';toggle.textContent=reminder.done?'Reabrir':'Listo';toggle.style.cssText='background:transparent;color:var(--accent)';
  toggle.onclick=async function(){var q=await fetch('/api/reminders/'+encodeURIComponent(reminder.id)+'/done?value='+(reminder.done?'false':'true'),{method:'PUT'});if(q.ok)syncReminders();else notify('No se pudo actualizar el recordatorio')};
  var del=document.createElement('button');del.type='button';del.textContent='Borrar';del.style.cssText='background:transparent;color:#ff9da7';
  del.onclick=async function(){if(!confirm('¿Borrar este recordatorio?'))return;var q=await fetch('/api/reminders/'+encodeURIComponent(reminder.id),{method:'DELETE'});if(q.ok)syncReminders();else notify('No se pudo borrar el recordatorio')};
  controls.append(toggle,del);item.append(text,controls);box.append(item)
 });
 var notice=document.getElementById('reminderNotice');
 if(notice){notice.classList.toggle('hidden',pending===0);notice.textContent='⏰ '+pending+' recordatorio'+(pending===1?' pendiente':'s pendientes')+' · ver'}
}
document.getElementById('reminderForm').onsubmit=async function(e){
 e.preventDefault();var content=document.getElementById('reminderInput').value.trim(),due=document.getElementById('reminderDue').value;if(!content)return;
 var r=await fetch('/api/reminders',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({content:content,due:due})});
 if(r.ok){document.getElementById('reminderInput').value='';document.getElementById('reminderDue').value='';await syncReminders()}else notify('No se pudo guardar el recordatorio')
};
document.getElementById('reminderNotice').onclick=async function(){drawer.classList.remove('open');settingsDrawer.classList.add('open');await syncReminders()};
async function syncTemplates(){
 var box=document.getElementById('templateList');if(!box)return;box.replaceChildren();
 var r=await fetch('/api/templates',{cache:'no-store'});if(!r.ok)return;
 var templates=(await r.json()).templates||[];
 if(!templates.length){box.append(drawerHint('Todavía no hay plantillas guardadas.'));return}
 templates.forEach(function(template){
  var item=document.createElement('div');item.style.cssText='display:flex;gap:7px;align-items:center;padding:6px 0;border-bottom:1px solid var(--edge)';
  var use=document.createElement('button');use.type='button';use.className='history-item';use.style.cssText='flex:1;margin:0;text-align:left';use.textContent=template.title;use.title=template.body;
  use.onclick=function(){input.value=template.body;input.focus();settingsDrawer.classList.remove('open')};
  var del=document.createElement('button');del.type='button';del.textContent='×';del.setAttribute('aria-label','Borrar plantilla '+template.title);del.style.cssText='background:transparent;padding:8px';
  del.onclick=async function(){if(!confirm('¿Borrar la plantilla '+template.title+'?'))return;var q=await fetch('/api/templates/'+encodeURIComponent(template.id),{method:'DELETE'});if(q.ok)syncTemplates();else notify('No se pudo borrar la plantilla')};
  item.append(use,del);box.append(item)
 })
}
document.getElementById('templateForm').onsubmit=async function(e){
 e.preventDefault();var title=document.getElementById('templateTitle').value.trim(),body=document.getElementById('templateBody').value.trim();if(!title||!body)return;
 var r=await fetch('/api/templates',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({title:title,body:body})});
 if(r.ok){document.getElementById('templateTitle').value='';document.getElementById('templateBody').value='';await syncTemplates()}else notify('No se pudo guardar la plantilla')
};
async function syncSkills(){
 var box=document.getElementById('skillList'),planSelect=document.getElementById('skillPlan');if(!box)return;
 var r=await fetch('/api/skills',{cache:'no-store'});if(!r.ok)return;
 var data=await r.json(),skills=data.skills||[],plans=data.plans||[];
 if(planSelect&&!planSelect.options.length){plans.forEach(function(p){var o=document.createElement('option');o.value=p.id;o.textContent=p.name;planSelect.appendChild(o)})}
 box.replaceChildren();
 if(!skills.length)box.append(drawerHint('Todavía no hay habilidades.'));
 skills.forEach(function(skill){
  var item=document.createElement('div');item.style.cssText='padding:8px 0;border-bottom:1px solid var(--edge);font-size:13px';
  var title=document.createElement('div');title.style.cssText='font-weight:600';title.textContent=skill.name+(skill.enabled?'':' (desactivada)');
  var info=document.createElement('div');info.style.cssText='color:var(--muted);font-size:12px;overflow-wrap:anywhere';info.textContent=(skill.description?skill.description+' · ':'')+'frases: '+skill.triggers.join(' | ');
  var controls=document.createElement('div');controls.style.cssText='display:flex;gap:9px;margin-top:4px';
  var toggle=document.createElement('button');toggle.type='button';toggle.textContent=skill.enabled?'Desactivar':'Activar';toggle.style.cssText='background:transparent;color:var(--accent)';
  toggle.onclick=async function(){var q=await fetch('/api/skills/'+encodeURIComponent(skill.id),{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({enabled:!skill.enabled})});if(q.ok)syncSkills();else notify('No se pudo actualizar la habilidad')};
  var edit=document.createElement('button');edit.type='button';edit.textContent='Editar frases';edit.style.cssText='background:transparent;color:var(--accent)';
  edit.onclick=async function(){var value=prompt('Frases que activan la habilidad (una por línea)',skill.triggers.join('\n'));if(value===null)return;var lines=value.split('\n').map(function(v){return v.trim()}).filter(function(v){return v});if(!lines.length){notify('Escribí al menos una frase.');return}var q=await fetch('/api/skills/'+encodeURIComponent(skill.id),{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({triggers:lines})});if(q.ok)syncSkills();else notify('No se pudieron guardar las frases')};
  var del=document.createElement('button');del.type='button';del.textContent='Borrar';del.style.cssText='background:transparent;color:#ff9da7';
  del.onclick=async function(){if(!confirm('¿Borrar la habilidad '+skill.name+'?'))return;var q=await fetch('/api/skills/'+encodeURIComponent(skill.id),{method:'DELETE'});if(q.ok)syncSkills();else notify('No se pudo borrar la habilidad')};
  controls.append(toggle,edit,del);item.append(title,info,controls);box.append(item)
 })
}
document.getElementById('skillForm').onsubmit=async function(e){
 e.preventDefault();var name=document.getElementById('skillName').value.trim(),plan=document.getElementById('skillPlan').value,triggers=document.getElementById('skillTriggers').value.split('\n').map(function(v){return v.trim()}).filter(function(v){return v});
 if(!name||!plan||!triggers.length)return;
 var r=await fetch('/api/skills',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({name:name,plan:plan,triggers:triggers})});
 if(r.ok){document.getElementById('skillName').value='';document.getElementById('skillTriggers').value='';await syncSkills()}else{var d={};try{d=await r.json()}catch(e){}notify(typeof d.detail==='string'?d.detail:'No se pudo guardar la habilidad')}
};
async function syncProjectInstructions(){
 var field=document.getElementById('projectInstructions');if(!field)return;
 var r=await fetch('/api/project-instructions?project='+encodeURIComponent(activeProject()),{cache:'no-store'});if(!r.ok)return;
 field.value=(await r.json()).instructions||''
}
document.getElementById('saveProjectInstructions').onclick=async function(){
 var field=document.getElementById('projectInstructions'),self=this;
 var r=await fetch('/api/project-instructions',{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({project:activeProject(),instructions:field.value.trim()})});
 if(r.ok){self.textContent='Instrucciones guardadas';setTimeout(function(){self.textContent='Guardar instrucciones'},1600)}else notify('No se pudieron guardar las instrucciones')
};
var speakingNode=null,speechAudio=null,speechUrl=null;
function plainForSpeech(text){return String(text||'').replace(/```[\s\S]*?```/g,' bloque de código omitido ').replace(/\[([^\]]+)\]\([^)]*\)/g,'$1').replace(/[#*_`>|]/g,' ').replace(/\s+/g,' ').trim().slice(0,4000)}
function ttsVoice(){try{return localStorage.getItem('iachat.ttsVoice')||''}catch(e){return ''}}
function stopSpeaking(){
 if(speechAudio){try{speechAudio.pause()}catch(e){}speechAudio=null}
 if(speechUrl){try{URL.revokeObjectURL(speechUrl)}catch(e){}speechUrl=null}
 if('speechSynthesis' in window&&window.speechSynthesis.speaking)window.speechSynthesis.cancel();
 speakingNode=null;try{refreshMessageActions()}catch(e){}
}
function speakWithBrowser(node){
 if(!('speechSynthesis' in window)){notify('Tu navegador no permite lectura en voz alta.');return}
 window.speechSynthesis.cancel();
 var utterance=new SpeechSynthesisUtterance(plainForSpeech(node.dataset.raw));utterance.lang='es-ES';
 var voices=window.speechSynthesis.getVoices().filter(function(v){return /^es/i.test(v.lang)});
 if(voices.length)utterance.voice=voices[0];
 speakingNode=node;try{refreshMessageActions()}catch(e){}
 utterance.onend=utterance.onerror=function(){if(speakingNode===node){speakingNode=null;try{refreshMessageActions()}catch(e){}}};
 window.speechSynthesis.speak(utterance)
}
async function speak(node){
 if(speakingNode===node){stopSpeaking();return}
 stopSpeaking();
 var text=plainForSpeech(node.dataset.raw);if(!text)return;
 speakingNode=node;try{refreshMessageActions()}catch(e){}
 try{
  var r=await fetch('/api/tts',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({text:text,voice:ttsVoice()})});
  if(speakingNode!==node)return;
  if(!r.ok){
   speakingNode=null;try{refreshMessageActions()}catch(e){}
   if(r.status===401){showLogin();return}
   notify('La voz del servidor no está disponible; uso la voz del navegador.');
   speakWithBrowser(node);return
  }
  var blob=await r.blob();if(speakingNode!==node)return;
  speechUrl=URL.createObjectURL(blob);speechAudio=new Audio(speechUrl);
  speechAudio.onended=speechAudio.onerror=function(){if(speakingNode===node)stopSpeaking()};
  await speechAudio.play();
 }catch(err){
  if(speakingNode===node){speakingNode=null;try{refreshMessageActions()}catch(e){};notify('No se pudo reproducir el audio.')}
 }
}
function loadTtsVoices(){
 var select=document.getElementById('ttsVoice');if(!select)return;
 fetch('/api/tts/voices',{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(function(d){
  if(!d||!Array.isArray(d.voices))return;
  select.replaceChildren();
  d.voices.forEach(function(v){var option=document.createElement('option');option.value=v.id;option.textContent=v.label;select.appendChild(option)});
  var saved=ttsVoice();if(saved&&Array.from(select.options).some(function(o){return o.value===saved}))select.value=saved;
  else if(d.default)select.value=d.default;
  select.onchange=function(){try{localStorage.setItem('iachat.ttsVoice',select.value)}catch(e){}}
 }).catch(function(){})
}
async function shareMessage(index){
 if(!conversationId)return;
 try{
  var r=await fetch('/api/conversations/'+encodeURIComponent(conversationId)+'/share',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({days:7,message_index:index})});
  if(!r.ok){notify('No se pudo crear el enlace del mensaje');return}
  var data=await r.json(),url=location.origin+'/share/'+data.token;
  await copyText(url);prompt('Enlace de sólo lectura de este mensaje (copiado al portapapeles):',url)
 }catch(e){notify('No se pudo compartir este mensaje')}
}
(function(){
 var Speech=window.SpeechRecognition||window.webkitSpeechRecognition,button=document.getElementById('dictate');
 if(!Speech||!button){if(button)button.hidden=true;return}
 var recognition=null,dictating=false;
 button.onclick=function(){
  if(dictating&&recognition){recognition.stop();return}
  recognition=new Speech();recognition.lang='es-ES';recognition.interimResults=false;recognition.continuous=false;recognition.maxAlternatives=1;
  var base=input.value.trim()?input.value.replace(/\s+$/,'')+' ':'';
  recognition.onresult=function(event){
   var text='';for(var i=event.resultIndex;i<event.results.length;i++){text+=event.results[i][0].transcript}
   text=text.trim();if(!text)return;
   input.value=base+text;base=input.value.replace(/\s+$/,'')+' ';input.focus()
  };
  recognition.onerror=function(event){
   if(event.error==='not-allowed'||event.error==='service-not-allowed')notify('Habilitá el micrófono del navegador para dictar.');
  };
  recognition.onend=function(){dictating=false;button.classList.remove('recording');button.setAttribute('aria-pressed','false')};
  try{dictating=true;button.classList.add('recording');button.setAttribute('aria-pressed','true');recognition.start()}catch(e){dictating=false;button.classList.remove('recording')}
 }
})();
(function(){
 var Speech=window.SpeechRecognition||window.webkitSpeechRecognition,button=document.getElementById('voiceMode');
 if(!Speech||!button){if(button)button.hidden=true;return}
 var active=false,recognition=null,turn=false,speaking=false,retryTimer=null;
 function sleep(ms){return new Promise(function(resolve){setTimeout(resolve,ms)})}
 function paint(){button.classList.toggle('recording',active);button.setAttribute('aria-pressed',String(active))}
 function clearRetry(){if(retryTimer){clearTimeout(retryTimer);retryTimer=null}}
 function stopVoiceMode(message){
  if(!active&&!turn&&!speaking){clearRetry();return}
  active=false;clearRetry();
  if(recognition){var r=recognition;recognition=null;try{r.abort()}catch(e){}}
  if(speaking){stopSpeaking();speaking=false}
  paint();if(message)notify(message)
 }
 window.stopVoiceMode=function(){stopVoiceMode()};
 function browserSpeak(text,onDone){
  if(!('speechSynthesis' in window)){onDone();return}
  try{window.speechSynthesis.cancel()}catch(e){}
  var utterance=new SpeechSynthesisUtterance(plainForSpeech(text));utterance.lang='es-ES';
  var voices=window.speechSynthesis.getVoices().filter(function(v){return /^es/i.test(v.lang)});
  if(voices.length)utterance.voice=voices[0];
  var done=false;function finish(){if(done)return;done=true;onDone()}
  utterance.onend=finish;utterance.onerror=finish;
  try{window.speechSynthesis.speak(utterance)}catch(e){finish()}
 }
 function voiceSpeak(text){
  return new Promise(function(resolve){
   var plain=plainForSpeech(text);
   if(!plain||!active){resolve();return}
   speaking=true;
   var finished=false;
   function finish(){
    if(finished)return;finished=true;speaking=false;
    if(speechUrl){try{URL.revokeObjectURL(speechUrl)}catch(e){}speechUrl=null}
    speechAudio=null;resolve()
   }
   function fallback(){if(!active){finish();return}browserSpeak(plain,finish)}
   fetch('/api/tts',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({text:plain,voice:ttsVoice()})}).then(function(r){
    if(!r.ok)throw Error('tts_unavailable');
    return r.blob()
   }).then(function(blob){
    if(!active){finish();return}
    speechUrl=URL.createObjectURL(blob);speechAudio=new Audio(speechUrl);
    speechAudio.onended=finish;speechAudio.onerror=fallback;
    return speechAudio.play().catch(function(){try{speechAudio.pause()}catch(e){}fallback()});
   }).catch(fallback);
  })
 }
 function scheduleListen(delay){
  clearRetry();
  if(!active||busy||turn||speaking)return;
  retryTimer=setTimeout(function(){retryTimer=null;startListening()},delay||300);
 }
 async function handleTurn(text){
  if(busy||turn||!active)return;
  turn=true;
  try{
   var before=document.querySelectorAll('.msg.assistant').length;
   input.value=text;saveDraft();
   document.getElementById('form').requestSubmit();
   await sleep(120);
   var deadline=Date.now()+300000;
   while(busy&&Date.now()<deadline)await sleep(300);
   if(busy){stopVoiceMode('El modo voz se detuvo: la respuesta tardó demasiado.');return}
   var nodes=Array.prototype.slice.call(document.querySelectorAll('.msg.assistant:not(.waiting):not(.error)'));
   var answer=nodes.length>before?nodes[nodes.length-1]:null;
   if(!answer){notify('No se pudo enviar el mensaje por voz. Seguí escuchando.');return}
   await voiceSpeak(answer.dataset.raw||answer.textContent||'');
  }catch(e){
   notify('El modo voz tuvo un problema. Tocá el botón para reintentar.')
  }finally{turn=false;if(active)scheduleListen(350)}
 }
 function startListening(){
  if(!active||busy||turn||speaking||recognition)return;
  var r=new Speech();r.lang='es-ES';r.interimResults=false;r.continuous=false;r.maxAlternatives=1;
  recognition=r;
  r.onresult=function(event){
   var text='';for(var i=event.resultIndex;i<event.results.length;i++)text+=event.results[i][0].transcript;
   text=text.trim();
   if(recognition===r){recognition=null;try{r.abort()}catch(e){}}
   if(active&&text)handleTurn(text);
  };
  r.onerror=function(event){
   if(recognition===r)recognition=null;
   if(event&&(event.error==='not-allowed'||event.error==='service-not-allowed')){stopVoiceMode('Habilitá el micrófono del navegador para usar el modo voz.');return}
   scheduleListen(600);
  };
  r.onend=function(){if(recognition===r)recognition=null;scheduleListen(300)};
  try{r.start()}catch(e){recognition=null;scheduleListen(800)}
 }
 button.onclick=function(){
  if(active){stopVoiceMode();return}
  active=true;paint();
  if(busy||turn){scheduleListen(600);return}
  notify('Modo voz activado: hablá y esperá la respuesta. Tocá el botón para salir.');
  startListening()
 }
})();
var findIndex=-1;
function findMatches(){var q=document.getElementById('findInput').value.trim().toLowerCase();if(!q)return [];return Array.prototype.filter.call(messages.querySelectorAll('.msg'),function(node){return String(node.dataset.raw||node.textContent||'').toLowerCase().indexOf(q)>=0})}
function paintFindStatus(matches){var q=document.getElementById('findInput').value.trim(),label=document.getElementById('findStatus');if(!q){label.textContent=''}else if(!matches.length){label.textContent='sin coincidencias'}else{label.textContent=(findIndex+1)+' de '+matches.length}}
function clearFindMarks(){Array.prototype.forEach.call(messages.querySelectorAll('.msg.highlight'),function(node){node.classList.remove('highlight')})}
function jumpToFind(step){var matches=findMatches();if(!matches.length){findIndex=-1;paintFindStatus(matches);return}clearFindMarks();findIndex=(findIndex+step+matches.length)%matches.length;var node=matches[findIndex];node.classList.add('highlight');node.scrollIntoView({block:'center'});paintFindStatus(matches);clearTimeout(node._highlightTimer);node._highlightTimer=setTimeout(function(){node.classList.remove('highlight')},2600)}
function openFind(){var bar=document.getElementById('findBar'),field=document.getElementById('findInput');bar.classList.remove('hidden');field.focus();field.select();findIndex=-1;jumpToFind(1)}
function closeFind(){document.getElementById('findBar').classList.add('hidden');clearFindMarks();findIndex=-1}
document.getElementById('find').onclick=function(){if(document.getElementById('findBar').classList.contains('hidden'))openFind();else closeFind()};
document.getElementById('findClose').onclick=closeFind;
document.getElementById('findNext').onclick=function(){jumpToFind(1)};
document.getElementById('findPrev').onclick=function(){jumpToFind(-1)};
document.getElementById('findInput').addEventListener('input',function(){findIndex=-1;jumpToFind(1)});
document.getElementById('findInput').addEventListener('keydown',function(e){if(e.key==='Enter'){e.preventDefault();jumpToFind(e.shiftKey?-1:1)}else if(e.key==='Escape'){e.preventDefault();closeFind()}});
init();if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js');
</script></body></html>"""

# The icon is drawn, not a file. Browsers, the service worker and installed apps
# key the image by URL, so a new query string is the only reliable way to replace
# a cached icon. The version is the digest of the drawing itself, so any change in
# iachat/icon.py changes the URL on the next start: there is no number to bump.
def _icon_version() -> str:
    return hashlib.sha256(render_icon(192)).hexdigest()[:10]


ICON_VERSION = _icon_version()


def icon_url(size: int) -> str:
    return f"/icons/icon-{size}.png?v={ICON_VERSION}"


MANIFEST = {
    "id": "/", "name": "IAchat", "short_name": "IAchat",
    "description": "Tu espacio privado de conversación",
    "start_url": "/", "scope": "/", "display": "standalone",
    "background_color": "#10151e", "theme_color": "#10151e",
    "icons": [
        {"src": icon_url(192), "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
        {"src": icon_url(512), "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}
    ]
}
SERVICE_WORKER = """const CACHE='iachat-shell-v19';
const ICONS=['/icons/icon-192.png?v=0','/icons/icon-512.png?v=0'];
const ASSETS=['/','/manifest.webmanifest'];
self.addEventListener('install',event=>{
 /* cache.addAll reuses the HTTP cache; the icons are refetched from the network. */
 event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(ASSETS).then(()=>Promise.all(ICONS.map(url=>fetch(url,{cache:'reload'}).then(response=>response.ok?cache.put(url,response.clone()):null).catch(()=>null))))).then(()=>self.skipWaiting()));
});
self.addEventListener('activate',event=>{
 event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));
});
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url);
 if(event.request.method!=='GET'||url.origin!==self.location.origin)return;
 if(url.pathname.startsWith('/api/')||url.pathname.startsWith('/auth/'))return;
 if(url.pathname==='/' ){
  event.respondWith(fetch(event.request,{cache:'no-store'}).then(response=>{
   if(response&&response.ok){const copy=response.clone();caches.open(CACHE).then(cache=>cache.put('/',copy))}
   return response;
  }).catch(()=>caches.match('/')));
  return;
 }
 if(ASSETS.includes(url.pathname)||url.pathname.startsWith('/icons/icon-')){
  event.respondWith(caches.match(event.request).then(cached=>cached||fetch(event.request)));
 }
});"""

# One source for the asset version: the HTML shell, the manifest and the worker
# must serve the same icon URLs.
HTML = HTML.replace("/icons/icon-192.png?v=0", icon_url(192))
SERVICE_WORKER = SERVICE_WORKER.replace("?v=0", f"?v={ICON_VERSION}")
