# Proveedores del Router

Un solo origen: **los secretos del environment `oracle-production` de GitHub**.
El resto son copias derivadas o estado. **Ningún valor de clave va al
repositorio, a un log ni al chat: sólo nombres de variables.**

## Dónde vive cada cosa

| Qué | Dónde | Se versiona |
| --- | --- | --- |
| Qué proveedores esperamos, endpoint, prioridad y variable de entorno | `config/providers.json` | Sí |
| Valores de las claves (origen único) | Secretos del environment `oracle-production` | No |
| Copia aplicada en el host | `/etc/router-providers.env` (root, 0600) | No |
| Credenciales cifradas antiguas del Router | `router.db` (`provider_credentials`) | No |

El Router carga al arrancar las credenciales cifradas de su base y **sólo usa
el entorno para proveedores que no estén ya registrados**. Por eso, desde el
2026-11-29, el servicio corre sin `ROUTER_MASTER_KEY`: no descifra esa tabla y
`/etc/router-providers.env` es la única fuente activa. El respaldo del archivo
anterior quedó en `/etc/router-service.env.bak-provider-cutover`.

Consecuencia práctica: **rotar una clave ahora sí funciona**. Se actualiza el
secreto en GitHub, se ejecuta **Migrar proveedores a Oracle** y se reinicia el
Router; no hay copia en la base que pise el valor nuevo.

## Estado verificado

Última verificación: **2026-11-29**, `router-readonly-probe.yml` run
`46295190329` (incluye una inferencia real) y `oracle-provider-cutover.yml`
run `46295098546`.

| Proveedor | Configurado | Modelos elegibles |
| --- | --- | --- |
| groq | sí | 3 |
| cloudflare | sí | 23 |
| openrouter | sí | 11 |
| nvidia | no | 0 |
| gemini, mistral, cerebras, sambanova | no | 0 |

OpenRouter estaba cargado sólo dentro de la base del Router, por eso no
aparecía en el entorno. En el corte se exportó a `/etc/router-providers.env`
junto con Cloudflare, Gemini y Groq (4 filas cifradas en la base). Gemini tiene
clave en el archivo pero esta versión del Router no lo registra desde el
entorno, así que no rutea.

## Restaurar en una VM nueva

1. Crear en GitHub → Settings → Environments → `oracle-production` los
   secretos que falten. La lista exacta sale de:

   ```bash
   python3 scripts/router_providers.py required-secrets
   ```

2. Ejecutar **Migrar proveedores a Oracle** (dispatch desde `main`). Fusiona las
   claves presentes en `/etc/router-providers.env`, sin borrar las que ya
   estaban, y reinicia el Router.

3. Ejecutar **Proveedores — un único origen** con `switch_to_env=si` si la VM
   trae credenciales persistidas en su base; es idempotente y hace rollback si
   algún proveedor deja de estar configurado.

4. Ejecutar **Router — verificar servicio y puerto 8010**. El log informa
   `ROUTER_CREDENTIALS_CONFIGURED/LOADED/NOT_LOADED`, los proveedores del
   inventario y, si se pide, una inferencia real.

5. Comparar el inventario con el manifiesto:

   ```bash
   python3 scripts/router_providers.py check --inventory inventario.json
   ```

   Sale con código 1 y una línea `PROVIDERS_DRIFT=...` por diferencia.

## Cargar los secretos desde lo que ya funciona (una vez)

La dirección GitHub → VM es automática (**Migrar proveedores a Oracle**). La
dirección inversa también se puede automatizar, pero GitHub no acepta valores
de secretos sin un token con permiso de administración, así que hace falta un
paso manual de 30 segundos:

1. Crear un token *fine-grained* con acceso sólo a este repositorio y permiso
   **Environments: Read and write** (o un PAT clásico con `repo`), con la vida
   más corta posible.
2. Guardarlo como secreto del **environment** `oracle-production` con el nombre
   `PROVIDERS_SYNC_TOKEN`.
3. Ejecutar **Copiar proveedores de la VM a los secretos de GitHub** con
   `apply=no`: lista qué nombres copiaría y qué falta en la VM, sin escribir.
4. Repetir con `apply=si`. El workflow lee `/etc/router-providers.env`, escribe
   sólo las variables declaradas en `config/providers.json` y comprueba que
   queden en el environment.
5. Borrar `PROVIDERS_SYNC_TOKEN` cuando la lista de secretos ya esté completa.
   El token no es un camino permanente: sin él, el workflow falla en el primer
   paso.

Ningún valor se imprime: viaja de la VM al runner y de ahí a la API de secretos
por stdin. Los archivos temporales se borran al final del job, incluso si falla.

## Limpieza pendiente

Las 4 filas de `provider_credentials` y el respaldo
`/etc/router-service.env.bak-provider-cutover` siguen en el host. Son inertes,
pero mantienen una copia cifrada de las claves. Se pueden borrar una vez que
los valores estén cargados como secretos de GitHub y la VM se pueda reconstruir
desde ahí.

## Agregar o quitar un proveedor

1. Editar `config/providers.json` (id, `env_var`, `base_url`, prioridad,
   `credential_storage`, `configured` esperado).
2. Agregar o quitar el secreto homónimo en el environment `oracle-production`.
3. Correr la migración y el probe; ajustar `verified_at` con la fecha de la
   corrida y la run que lo verificó.

`tests/test_router_providers_manifest.py` falla si el manifiesto se separa de
la lista de proveedores directos de IAchat o si deja de ser consistente.
