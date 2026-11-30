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
- enlaces de sólo lectura con vencimiento y revocación;
- cuota diaria de turnos por usuario y registro de actividad para administradores;
- borrado de la cuenta y de todos sus datos por el propio usuario;
- conexión exclusiva con Router por HTTP;
- health check;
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
- `GET /api/conversations/{id}/export?format=md|pdf` — exportar una conversación
- `POST /api/conversations/{id}/share` — crear un enlace de sólo lectura (`days`, 1–30)
- `GET /api/conversations/{id}/shares` — enlaces activos
- `DELETE /api/shares/{token}` — revocar un enlace
- `GET /share/{token}` — página pública de sólo lectura (sin sesión)
- `GET /api/usage` — turnos consumidos hoy y límite vigente
- `GET /api/audit` — actividad reciente (sólo administradores)
- `POST /api/account/delete` — borrar la cuenta propia y sus datos

## Límite de responsabilidad

IAchat conversa y conserva el hilo. No selecciona proveedores, no administra claves y no implementa lógica de routing. Esa responsabilidad pertenece a Router.

## Persistencia real en despliegue

**Importante:** SQLite guarda los datos en el archivo definido por `IACHAT_DB`. El contenedor utiliza `/data/iachat.db`, pero declarar `VOLUME /data` **no crea automáticamente un disco persistente** en el servicio de hosting. Si se despliega con Docker, configurar y verificar un volumen/disk persistente montado en `/data`; comprobar la retención de las conversaciones y memorias tras reinicio y redespliegue. Sin volumen persistente el historial y la memoria pueden perderse.

En el despliegue real en Oracle (systemd, sin contenedor) **`/data` no existe**: es una ruta que sólo declara el `Dockerfile` y no interviene en esa instalación. La base vive en `~/Proyecto/Datos/IAchat/iachat.db` y los respaldos en `/var/backups/iachat`, ambos sobre `/dev/sda1`, el **único disco de arranque** de la VM (sin volumen adicional ni iSCSI). Ese disco sobrevive reinicios y redespliegues, pero no la terminación de la instancia. Verificado con el workflow de sólo lectura `oracle-readonly-access.yml`; ver [docs/DEPLOY_ORACLE.md](docs/DEPLOY_ORACLE.md#almacenamiento-de-la-vm-verificado).

La memoria actual se guarda **explícitamente** desde el panel Memoria de la PWA. No extrae recuerdos automáticamente, ni resume conversaciones, ni promete búsqueda semántica. Hasta 30 recuerdos (máximo 6000 caracteres combinados de contexto) se envían como referencias al Router en cada mensaje. El historial guardado y los recuerdos son entidades independientes.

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

Desde el menú (⋯) de una conversación se crea un enlace de sólo lectura válido entre 1 y 30 días. `/share/{token}` es público para quien tenga el enlace, no pide sesión y muestra el texto escapado, sin HTML ni scripts. El autor puede revocarlo antes del vencimiento; al borrar la conversación también se revocan sus enlaces. No compartas enlaces de conversaciones con información sensible.
