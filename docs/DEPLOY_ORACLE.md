# Despliegue manual de IAchat en Oracle

La acción **Desplegar IAchat en Oracle** se ejecuta únicamente con `workflow_dispatch`: no se dispara con cada commit.

## Preparación de GitHub

1. Repositorio `lgomezpallo/I.achat.Full` → **Settings** → **Environments** → **New environment** → nombre exacto `oracle-production`. Recomendado: activar **Required reviewers** para aprobar cada despliegue.
2. En ese entorno, **Environment secrets** → crear estos cuatro secretos:
   - `ORACLE_HOST`: IP pública o dominio de **la VM actual**, sin `https://` ni puerto.
   - `ORACLE_USER`: nombre del usuario SSH de la VM (habitualmente `ubuntu`).
   - `ORACLE_SSH_KEY`: contenido completo de una **clave privada exclusiva de despliegue**, incluida la cabecera y el pie. **No pegarla en el repositorio ni en chats.**
   - `ORACLE_KNOWN_HOSTS`: línea de `known_hosts` que identifique la clave de host SSH **validada previamente** para esa VM. No confiar ciegamente en un resultado de `ssh-keyscan` sin verificar su huella.
3. La clave pública correspondiente debe estar autorizada en `~/.ssh/authorized_keys` del usuario de la VM. Esto requiere acceso inicial a Oracle. **Subir la clave privada a GitHub no autoriza por sí solo el acceso a Oracle.**
4. Recomendado: crear un usuario de despliegue con permisos limitados en lugar de reutilizar la clave administrativa de la VM. Si se compartió una clave privada fuera del equipo de administración, revocarla/rotarla cuando haya acceso.

## Preparación de Oracle (una vez)

El despliegue usa `rsync`, `tar`, `python`, entorno `.venv` ya existente, y `sudo -n systemctl restart iachat` y `sudo -n systemctl is-active iachat`. Verificar permisos no interactivos de sudo para esas operaciones, sin dar privilegios adicionales.

Ruta esperada: `~/Proyecto/Aplicaciones/IAchat`. Servicio: `iachat.service`. El despliegue toma el puerto local del propio unit (`ExecStart --port`), así que funciona igual con `8000` o `8001`.

Antes de reiniciar, el despliegue crea `/etc/iachat/auth.env` (root:root, 0600) con `IACHAT_AUTH_SECRET` si todavía no existe, y lo carga por systemd junto con las credenciales de Google. Nunca imprime el valor y jamás lo rota: si el archivo existe, se respeta.

### Backend Router (obligatorio)

IAchat no recibe claves de proveedores: toda la inferencia pasa por Router. Crear en la VM `/etc/iachat-router.env` (`root:root`, `0600`) —es el archivo que declara el unit actual—; también se acepta la ruta heredada `/etc/iachat/router.env`:

```ini
ROUTER_URL=http://127.0.0.1:8010
ROUTER_TOKEN=TOKEN_DE_IACHAT
```

El instalador valida permisos, URL loopback y presencia del token **sin imprimir valores**, comprueba `http://127.0.0.1:8010/health` (sin inferencia) y recién entonces reinicia `iachat` con `IACHAT_BACKEND=router`. Si Router no responde o el archivo falta, el despliegue se aborta y se revierte; no vuelve al backend integrado.

## Operación

Un merge a `main` **no despliega**. El orden es:

1. Ejecutar **Router — verificar servicio y puerto 8010 (solo lectura)** y confirmar `PORT_8010_LISTEN=1`, `PORT_8010_NON_LOOPBACK=0`, `ROUTER_HEALTH_HTTP=200` y `ROUTER_AUTH_PROBE=ok_no_inference` (prueba de autenticación con cuerpo inválido, sin ejecutar modelos).
2. Entrar a **Actions** → **Desplegar IAchat en Oracle** → **Run workflow**, rama `main`.

Primero se ejecutan `pytest` y `compileall`. Sólo tras aprobar las pruebas y existir los secretos se intenta conectar a la VM.

El instalador respalda archivos antes de reemplazarlos, preserva `.git`, `.venv` y archivos SQLite, actualiza dependencias, reinicia el servicio y comprueba `/health`. Si falla intenta revertir. **Esto todavía requiere una prueba real**; no equivale a una garantía absoluta de rollback de base de datos o migraciones de esquema.

## Cuota diaria de turnos

Sin configuración adicional, IAchat permite 150 turnos que llegan a un modelo por usuario y día UTC. Para otro valor, definir `IACHAT_DAILY_TURN_LIMIT` en el entorno que carga el servicio (el mismo archivo o unit que ya provee `IACHAT_BACKEND`); `0` desactiva el límite. El contador se guarda en SQLite y no se reinicia al reiniciar el servicio. Cuentan igual los turnos de chat, la generación y edición de archivos, las sugerencias de memoria y los registros estructurados. Al agotarse, la API responde `429 daily_limit_reached`; `GET /api/usage` informa consumo y resto.

## Enlaces compartidos

Los enlaces creados con `POST /api/conversations/{id}/share` son públicos durante su vigencia. La página `/share/{token}` no requiere sesión ni pasa por Router, y sirve el contenido escapado con `Cache-Control: no-store`. No publicar enlaces de conversaciones sensibles; se revocan desde la API o borrando la conversación.

## Respaldo automático de SQLite

Cada despliegue instala (de forma idempotente) `iachat-backup.service` y `iachat-backup.timer`: un snapshot diario a las 03:20 UTC en `/var/backups/iachat`, con retención de los 14 archivos más recientes y verificación de `integrity_check` en la misma corrida. El directorio queda en `0700` y cada snapshot en `0600`; el servicio se lee por su PID real, así que el respaldo sigue la base que usa `iachat` aunque cambie el working directory.

El primer snapshot se ejecuta durante el despliegue. Si falla se emite `::warning::Backup timer not installed` y la publicación continúa, porque IAchat ya pasó sus verificaciones: un respaldo roto no debe revertir un release sano, pero tampoco debe pasar inadvertido.

- `IACHAT_DB_BACKUP_DIR` y `IACHAT_DB_BACKUP_KEEP` cambian destino y retención al reinstalar: `sudo bash scripts/install_backup_timer.sh ~/Proyecto/Aplicaciones/IAchat`.
- `sudo systemctl list-timers iachat-backup.timer` confirma la próxima corrida; `journalctl -u iachat-backup` muestra fallos.
- `python3 scripts/verify_backup.py ARCHIVO` prueba que la copia abre, pasa `integrity_check` y `foreign_key_check`, e informa sólo conteos de filas.
- Cada despliegue corre además `python3 scripts/restore_drill.py`: copia el snapshot más nuevo a un temporal privado, lo abre en modo lectura-escritura, verifica integridad y conteos, y borra la copia. Si falla emite un `::warning::` con el nombre del error, sin datos de usuarios.
- Restaurar es manual y con el servicio detenido: copiar el snapshot sobre `IACHAT_DB` como root `0600`, borrar `-wal`/`-shm` viejos y reiniciar. El respaldo vive en la misma VM y en el mismo disco que la base, así que hay que copiarlo fuera del host para protegerlo de perder la máquina.

### Almacenamiento de la VM (verificado)

En la VM **no existe `/data`**. Esa ruta sólo la declara el `Dockerfile` (`ENV IACHAT_DB=/data/iachat.db`, `VOLUME ["/data"]`) y no interviene en el despliegue systemd: no hay que montar ni verificar ningún volumen en `/data`.

La base (`~/Proyecto/Datos/IAchat/iachat.db`) y los respaldos (`/var/backups/iachat`) están sobre `/dev/sda1`, el **único disco de arranque** de la instancia: no hay volumen de bloque adicional ni sesiones iSCSI. Ese disco sobrevive reinicios y redespliegues, pero no la terminación de la instancia; por eso el respaldo debe copiarse fuera.

Comprobado con el workflow de sólo lectura `.github/workflows/oracle-readonly-access.yml`: `DATA_DB=/home/ubuntu/Proyecto/Datos/IAchat/iachat.db`, `DATA_DB_PRESENT=yes`, `DATA_DB_MOUNT=/dev/sda1 ext4`, `DATA_ROOT_MOUNT=/dev/sda1 ext4`, `DATA_HOME_MOUNT=/dev/sda1 ext4`, `DATA_PATH_PRESENT=no`, `DISK_LAYOUT=sda 46.6G disk`, `ISCSI_SESSIONS=0`. No hace falta volver a buscarlo: `/data` no existe en la VM.

## Proxy Caddy del sitio público

El despliegue no toca Caddy. `https://ia-chat.duckdns.org` no abre si su bloque desaparece del `/etc/caddy/Caddyfile`: Caddy redirige el puerto 80 a HTTPS y corta el saludo TLS con `internal error` porque no tiene certificado para ese nombre.

El bloque necesario (iachat escucha en `127.0.0.1:8001` según el unit):

```caddyfile
ia-chat.duckdns.org {
    encode gzip
    reverse_proxy 127.0.0.1:8001
}
```

Después de editarlo: `sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile` y `sudo systemctl reload caddy`. Caddy emite o reutiliza el certificado solo, por HTTP-01 en el puerto 80. Para comprobar: `curl -sI https://ia-chat.duckdns.org/` y `curl -s https://ia-chat.duckdns.org/health`.

## Advertencias

- No poner credenciales en `git remote`, commits, tickets o mensajes de chat.
- El sitio web de IAchat y Router tienen credenciales distintas; no modificar sus claves para habilitar este despliegue.
- No se comprueba la inferencia de Router durante la publicación, para evitar gastar cuota. Hacer luego una prueba funcional controlada desde IAchat.
