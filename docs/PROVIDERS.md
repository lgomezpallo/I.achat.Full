# Proveedores del Router

Este documento y `config/providers.json` existen para que las credenciales de
proveedores no se pierdan entre despliegues. **Ningún valor de clave va al
repositorio, a un log ni al chat: sólo nombres de variables.**

## Dónde vive cada cosa

| Qué | Dónde | Se versiona |
| --- | --- | --- |
| Qué proveedores esperamos, su endpoint, prioridad y variable de entorno | `config/providers.json` | Sí |
| Valores de las claves de origen `env` | Secretos del environment `oracle-production` de GitHub | No |
| Copia aplicada en el host | `/etc/router-providers.env` (root, 0600) | No |
| Claves que el propio Router guarda (hoy OpenRouter) | Base del Router en la VM | No |

El Router lee su entorno al arrancar, así que toda clave de origen `env` debe
estar en `/etc/router-providers.env` y cargarse con el workflow
**Migrar proveedores a Oracle**, que ahora toma la lista de
`config/providers.json`.

## Estado verificado

Última verificación: **2026-11-29**, con `router-readonly-probe.yml`
(run `46293436742`), consultando `/diagnostics/inventory` del Router.

| Proveedor | Configurado | Modelos elegibles |
| --- | --- | --- |
| groq | sí | 3 |
| cloudflare | sí | 23 |
| openrouter | sí | 11 |
| nvidia | no | 0 |
| gemini, mistral, cerebras, sambanova | no | 0 |

OpenRouter **sí está cargado**, pero dentro del Router: no aparece en
`/etc/router-providers.env` ni en el entorno del proceso. Por eso una
auditoría que sólo mire ese archivo lo da por ausente; la fuente de verdad es
el inventario del Router.

## Restaurar en una VM nueva

1. Crear en GitHub → Settings → Environments → `oracle-production` los
   secretos que falten. La lista exacta sale de:

   ```bash
   python3 scripts/router_providers.py required-secrets
   ```

2. Ejecutar el workflow **Migrar proveedores a Oracle** (dispatch desde
   `main`). Fusiona las claves presentes en `/etc/router-providers.env`, sin
   borrar las que ya estaban, y reinicia el Router.

3. Ejecutar **Router — verificar servicio y puerto 8010**. El log informa
   `ROUTER_CREDENTIALS_CONFIGURED/LOADED/NOT_LOADED` y, por proveedor,
   `configured` y sus modelos elegibles.

4. Si el inventario no coincide con el manifiesto, descargarlo y comparar:

   ```bash
   python3 scripts/router_providers.py check --inventory inventario.json
   ```

   Sale con código 1 y una línea `PROVIDERS_DRIFT=...` por diferencia.

Para OpenRouter y cualquier proveedor con `credential_storage: router_db`, la
clave vive en la base del Router: además de cargar su secreto de GitHub, hay
que volver a registrarla en el Router para que quede `configured`.

## Agregar o quitar un proveedor

1. Editar `config/providers.json` (id, `env_var`, `base_url`, prioridad,
   `credential_storage`, `configured` esperado).
2. Agregar o quitar el secreto homónimo en el environment `oracle-production`.
3. Correr la migración y el probe; ajustar `verified_at` con la fecha de la
   corrida.

`tests/test_router_providers_manifest.py` falla si el manifiesto se separa de
la lista de proveedores directos de IAchat o si deja de ser consistente.
