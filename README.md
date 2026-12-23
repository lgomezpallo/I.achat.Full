# IAchat

Chat conversacional independiente de proveedores. Toda inferencia pasa por **Router**; IAchat no conoce modelos ni API keys de proveedores.

## Funciones actuales

- interfaz web responsive e instalable como PWA;
- API conversacional;
- historial persistente en SQLite;
- recuperación y borrado de conversaciones desde el servidor;
- memoria explícita y editable entre conversaciones;
- control de conversaciones: renombrar, fijar, archivar, mover y exportar a PDF o Markdown;
- acciones por mensaje: copiar, regenerar la última respuesta y editar el último turno;
- adjuntos por turno: hasta tres documentos de hasta 8 MB (PDF, EPUB, DOCX, XLSX, PPTX, ODT, ODS, ODP, RTF, TXT, MD, CSV, JSON, HTML, XML, YAML y otros formatos de texto) y hasta cinco imágenes (JPG, PNG, WebP) de 2 MB cada una, extraídos localmente;
- análisis de textos largos, libros y capítulos adjuntos: con un pedido explícito (por ejemplo «analizá este capítulo» o «resumí el libro por capítulos») acepta documentos de hasta 8 MB y 240 000 caracteres, detecta capítulos, resume hasta 120 000 caracteres en cuatro fragmentos y entrega resumen general, ideas clave, personajes y repaso por capítulo en un Markdown descargable; si el texto supera el límite analizado, lo aclara y ofrece seguir con la continuación; si adjuntás el archivo en el mensaje siguiente sin escribir nada, hereda el pedido anterior (por ejemplo «analizá el primer capítulo» analiza solo ese capítulo, elegido por su título como «Capítulo 1» y no por la portada o la contratapa); el informe sigue los puntos que pide el mensaje (situación, personajes, ambientes, etc.); el texto del documento queda guardado en la conversación para que las preguntas siguientes sigan viéndolo;
- búsqueda web acotada sobre RSS públicos (Bing, Bing News y Google News, eligiendo noticias para temas de actualidad), entradas de Wikipedia para temas generales y lectura de páginas HTTPS para verificar los datos;
- generación de imágenes pedidas explícitamente en el chat («dibujá…», «generá una imagen de…») con un proveedor gratuito sin clave (Pollinations; Cloudflare Workers AI se usa primero si hay credenciales), guardadas por usuario en SQLite;
- archivos propios descargables (`.txt`, `.md`, `.csv`, `.json`, `.html`, `.pdf`, `.docx`, `.xlsx`) creados o editados desde el chat;
- registros estructurados persistentes por usuario con exportación a Excel;
- memoria automática conservadora de preferencias explícitas, con registro reversible;
- búsqueda en el historial y agrupación de conversaciones por proyecto;
- cuentas por usuario e inicio de sesión con Google (OIDC);
- exportación completa de datos de la cuenta;
- enlaces de sólo lectura con vencimiento y revocación, de una conversación o de un mensaje suelto;
- notas rápidas, recordatorios con vencimiento y plantillas de mensaje, por usuario;
- instrucciones permanentes por proyecto, aplicadas como configuración del usuario;
- dictado por voz y lectura en voz alta con las voces del navegador (el audio no sale del dispositivo);
- `GET /metrics` con contadores agregados, sin identidades ni contenido;
- cuota diaria de turnos por usuario y registro de actividad para administradores;
- borrado de la cuenta y de todos sus datos por el propio usuario;
- conexión exclusiva con Router por HTTP;
- `GET /health`, `GET /ready` y sondeo de Router (`GET /api/router/status`);
- tests automáticos y CI.

## Arranque

```sh
python -m pip install -e .
export ROUTER_URL='http://localhost:8010'
export ROUTER_TOKEN='...'
export IACHAT_DB='./iachat.db'
uvicorn iachat.app:app --host 0.0.0.0 --port 8000
```

Abrí `http://localhost:8000`.

### Variables de entorno

| Variable | Para qué sirve |
| --- | --- |
| `ROUTER_URL`, `ROUTER_TOKEN` | Endpoint y token del Router. Obligatorias con `IACHAT_BACKEND=router`. |
| `IACHAT_BACKEND` | `router` (por defecto en despliegue) o `integrated` (proveedores directos, legado). |
| `IACHAT_DB` | Ruta del archivo SQLite. Por defecto `iachat.db`. |
| `IACHAT_AUTH_SECRET` | Clave con la que se firma la cookie de sesión. Sin ella no se puede iniciar sesión. |
| `IACHAT_PASSWORD` | Contraseña de recuperación de la cuenta `admin` inicial. |
| `IACHAT_DAILY_TURN_LIMIT` | Turnos por usuario y día UTC. `150` por defecto; `0` desactiva el tope. |
| `IACHAT_GOOGLE_CLIENT_ID`, `IACHAT_GOOGLE_CLIENT_SECRET`, `IACHAT_PUBLIC_ORIGIN` | Inicio de sesión con Google. Ver [docs/GOOGLE_OIDC.md](docs/GOOGLE_OIDC.md). |

## Autenticación y cuentas

Cada usuario tiene su propio historial, memorias, archivos y registros. La sesión es una cookie firmada con HMAC (`IACHAT_AUTH_SECRET`), `HttpOnly`, `Secure` y `SameSite=Lax`, válida 30 días. La cuenta `admin` puede crear, habilitar y deshabilitar cuentas desde Opciones → Administrar cuentas; el último administrador habilitado no puede borrarse.

Con Google configurado aparece **Continuar con Google**: flujo OIDC Authorization Code + PKCE, con validación de firma RS256, issuer, audience, expiración, `state`, `nonce` y `sub`. La identidad se asocia sólo al `sub` verificado, nunca al email, y no fusiona cuentas existentes. La contraseña queda como método de recuperación. Sin credenciales de Google el botón no se muestra; sin `IACHAT_AUTH_SECRET` el login responde `503 auth_not_configured`.

## API

- `GET /` — cliente web/PWA
- `GET /health`
- `POST /api/chat`
- `GET /api/conversations` — listado desde SQLite
- `GET /api/conversations/{id}`
- `DELETE /api/conversations/{id}`
- `POST /api/memories/suggest` — sugerencias de recuerdos a partir de `conversation_id` (pasa por Router, no se guarda automáticamente)
- `GET /api/memories` — consultar recuerdos
- `POST /api/memories` — crear un recuerdo (`content`)
- `PUT /api/memories/{id}` — editar recuerdo
- `DELETE /api/memories/{id}` — borrar recuerdo
- `PUT /api/conversations/{id}/title` — renombrar
- `PUT /api/conversations/{id}/pinned?value=true` — fijar o soltar
- `PUT /api/conversations/{id}/archived?value=true` — archivar o desarchivar
- `PUT /api/conversations/{id}/project` — mover a un proyecto (`project`, hasta 60 caracteres; vacío = General)
- `GET /api/conversations?project=&archived=` — filtrar por proyecto e incluir archivadas
- `GET /api/conversations/search?q=&project=` — buscar en el historial (mínimo 2 caracteres)
- `GET /api/conversations/{id}/export?format=md|pdf` — exportar una conversación
- `GET /api/export` — exportar todas las conversaciones y memorias propias en JSON
- `GET /api/files` — archivos propios
- `POST /api/files` / `PUT /api/files/{id}` / `DELETE /api/files/{id}` — crear, editar y borrar archivos
- `POST /api/files/generate` — generar o editar un archivo con el modelo según una instrucción
- `GET /api/files/{id}/download` — descargar el archivo renderizado (PDF, DOCX, XLSX reales)
- `POST /api/conversations/{id}/share` — crear un enlace de sólo lectura (`days`, 1–30; `message_index` opcional para compartir un solo mensaje)
- `GET /api/conversations/{id}/shares` — enlaces activos
- `DELETE /api/shares/{token}` — revocar un enlace
- `GET /share/{token}` — página pública de sólo lectura (sin sesión)
- `GET /api/notes` / `POST /api/notes` / `PUT /api/notes/{id}` / `DELETE /api/notes/{id}` — notas rápidas
- `GET /api/reminders?include_done=` / `POST /api/reminders` / `PUT /api/reminders/{id}` / `PUT /api/reminders/{id}/done?value=` / `DELETE /api/reminders/{id}` — recordatorios (`due` en formato `YYYY-MM-DD`)
- `GET /api/templates` / `POST /api/templates` / `DELETE /api/templates/{id}` — plantillas de mensaje (`title`, `body`)
- `GET /api/project-instructions?project=` / `PUT /api/project-instructions` — instrucciones permanentes por proyecto (`project` vacío = General)
- `GET /metrics` — contadores agregados en formato Prometheus, sin sesión y sin datos personales
- `GET /api/usage` — turnos consumidos hoy y límite vigente
- `GET /api/audit` — actividad reciente (sólo administradores)
- `POST /api/account/delete` — borrar la cuenta propia y sus datos
- `GET /api/memories/automatic-log` — registro de memorias capturadas automáticamente
- `POST /api/memories/automatic-log/{event_id}/undo` — deshacer una captura automática
- `GET /api/router/status` — configuración, alcance y estado del Router (sólo health, no inferencia extremo a extremo)
- `GET /ready` — `503` si falta Router o proveedores
- `POST /auth/login`, `POST /auth/logout`, `GET /auth/status`
- `GET /auth/google/start`, `GET /auth/google/callback` — inicio de sesión con Google

## Límite de responsabilidad

IAchat conversa y conserva el hilo. No selecciona proveedores, no administra claves y no implementa lógica de routing. Esa responsabilidad pertenece a Router.

## Persistencia real en despliegue

**Importante:** SQLite guarda los datos en el archivo definido por `IACHAT_DB`. El contenedor utiliza `/data/iachat.db`, pero declarar `VOLUME /data` **no crea automáticamente un disco persistente** en el servicio de hosting. Si se despliega con Docker, configurar y verificar un volumen/disk persistente montado en `/data`; comprobar la retención de las conversaciones y memorias tras reinicio y redespliegue. Sin volumen persistente el historial y la memoria pueden perderse.

En el despliegue real en Oracle (systemd, sin contenedor) **`/data` no existe**: es una ruta que sólo declara el `Dockerfile` y no interviene en esa instalación. La base vive en `~/Proyecto/Datos/IAchat/iachat.db` y los respaldos en `/var/backups/iachat`, ambos sobre `/dev/sda1`, el **único disco de arranque** de la VM (sin volumen adicional ni iSCSI). Ese disco sobrevive reinicios y redespliegues, pero no la terminación de la instancia. Verificado con el workflow de sólo lectura `oracle-readonly-access.yml`; ver [docs/DEPLOY_ORACLE.md](docs/DEPLOY_ORACLE.md#almacenamiento-de-la-vm-verificado).

La memoria se guarda **explícitamente** desde el panel Memoria de la PWA: podés escribirla vos o pedirla desde el chat con «recordá que…» / «guardá que…». Además existe una captura **automática conservadora**: si un mensaje es una preferencia estable en primera persona («prefiero…», «me gusta…», «no me gusta…», «quiero que me respondas…»), se guarda sin llamar al modelo. Esa captura descarta datos sensibles (credenciales, salud, finanzas, contacto), no reemplaza memorias ajenas al mismo tema y queda listada en Opciones → «Ver recuerdos automáticos recientes», donde se puede deshacer una por una. No resume conversaciones con el modelo ni promete búsqueda semántica. Hasta 30 recuerdos (máximo 6000 caracteres combinados de contexto) se envían como referencias al Router en cada mensaje. El historial guardado y los recuerdos son entidades independientes.

El contexto largo se maneja con un **registro extractivo versionado**: las frases explícitas del usuario (decisiones, correcciones, pendientes) se citan con su mensaje de origen, y cuando el historial excede el límite se recuperan por coincidencia léxica sólo fragmentos de la misma conversación. Nada de eso se presenta como un hecho verificado ni como instrucción.

**Seguridad:** habilitar `IACHAT_PASSWORD` y `IACHAT_AUTH_SECRET` (valor secreto fuerte) y usar HTTPS en producción. El acceso sin configurar contraseña deja las API privadas sin autenticación. Nunca publicar claves ni el archivo SQLite.

## Respaldo de la base

El despliegue instala `iachat-backup.timer`, que toma todos los días a las 03:20 UTC un snapshot consistente de SQLite (API de backup online, sin detener el servicio) en `/var/backups/iachat` y conserva los 14 más recientes. El directorio es `0700`, cada archivo `0600`, y la retención nunca toca archivos ajenos al respaldo. Para instalarlo o reinstalarlo a mano:

```sh
sudo bash scripts/install_backup_timer.sh ~/Proyecto/Aplicaciones/IAchat
python3 scripts/verify_backup.py /var/backups/iachat/iachat-AAAAMMDDTHHMMSSZ.db
```

El verificador abre la copia en sólo lectura, corre `integrity_check` y `foreign_key_check` e informa únicamente conteos de filas, nunca contenido. `python3 scripts/restore_drill.py` va un paso más allá: copia el snapshot más reciente a un temporal privado, lo abre como base restaurada (lectura y escritura), comprueba integridad y conteos, y borra la copia. El despliegue lo ejecuta en cada publicación. Restaurar es manual y con el servicio detenido: copiar el archivo sobre `IACHAT_DB` (root, `0600`), borrar `-wal`/`-shm` viejos y reiniciar `iachat`. El respaldo vive en la misma VM y en el mismo disco (`/dev/sda1`) que la base: para protegerlo de perder el host hay que copiarlo afuera.

## Sugerencias de memoria

Desde el panel de Memoria, abrí una conversación y tocá «Sugerir recuerdos de este chat». IAchat pide a Router que proponga hasta tres datos estables; podés editar, aprobar o descartar. Nada queda registrado sin aprobación. Las sugerencias generadas por IA pueden ser erróneas: revisarlas antes de guardar. Esta función todavía no genera sugerencias automáticamente al terminar cada chat.

## Límite diario y control

`IACHAT_DAILY_TURN_LIMIT` define cuántos turnos que llegan a un modelo puede usar cada usuario por día UTC. El valor por defecto es `150`; `0` desactiva el límite. Al agotarse, `/api/chat` responde `429 daily_limit_reached` con `Retry-After` hasta la medianoche UTC, y `GET /api/usage` muestra el consumo. También consumen turno la generación o edición de archivos, las sugerencias de memoria y los registros estructurados, de modo que el tope no se pueda esquivar usando una herramienta en lugar de un chat. Las acciones que no consultan un modelo (guardar un recuerdo explícito, renombrar, mover, archivar) no consumen turno. El contador vive en SQLite, así que sobrevive a reinicios.

Los administradores ven la actividad reciente (inicios de sesión, borrados, enlaces, cambios de cuentas) en Opciones → Administrar cuentas. El registro guarda sólo usuario, acción, referencia corta y fecha; nunca el contenido de los mensajes, tokens ni claves.

Cada usuario puede borrar su cuenta y todos sus datos desde Opciones. Se exige escribir el nombre de usuario y, en cuentas con contraseña, la contraseña actual. El último administrador habilitado no puede borrarse, para no dejar la instalación sin operador.

## Enlaces para compartir

Desde el menú (⋯) de una conversación se crea un enlace de sólo lectura válido entre 1 y 30 días. `/share/{token}` es público para quien tenga el enlace, no pide sesión y muestra el texto escapado, sin HTML ni scripts. El autor puede revocarlo antes del vencimiento; al borrar la conversación también se revocan sus enlaces. Compartir un mensaje suelto (acción «Compartir» debajo de una respuesta) genera un enlace que muestra sólo ese mensaje y ni siquiera el título de la conversación. No compartas enlaces de conversaciones con información sensible.

## Notas, recordatorios, plantillas e instrucciones

En Opciones están las notas rápidas, los recordatorios (con fecha de vencimiento opcional y vista de pendientes), las plantillas de mensaje y las instrucciones del proyecto activo. Todo se guarda por usuario en SQLite, se puede editar o borrar y desaparece al borrar la cuenta. Las notas y recordatorios no se envían al modelo: sólo entran al chat si los insertás como texto. Las instrucciones de proyecto sí se agregan al contexto como configuración del usuario, no como reglas del sistema. Los recordatorios se avisan dentro de la app cuando la fecha llegó; no envían notificaciones push ni correo.

El dictado usa el reconocimiento de voz del navegador y la lectura en voz alta su `speechSynthesis` (o la voz del servidor si está disponible); si el navegador no las soporta, el botón correspondiente no aparece. El botón de auriculares activa el modo de conversación por voz: escucha, envía lo que dijiste, lee la respuesta en voz alta y vuelve a escuchar hasta que lo apagues o cambies de conversación. IAchat no recibe ni almacena audio.
