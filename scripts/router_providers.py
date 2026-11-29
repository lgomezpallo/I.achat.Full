#!/usr/bin/env python3
"""Inventario declarativo de proveedores del Router.

El archivo `config/providers.json` es la única fuente de verdad sobre qué
proveedores esperamos, con qué variable de entorno se autentican y dónde
vive cada credencial. Este script nunca imprime valores de claves.

Uso:
    python3 scripts/router_providers.py show
    python3 scripts/router_providers.py required-secrets
    python3 scripts/router_providers.py check --inventory inventario.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

MANIFEST = Path(__file__).resolve().parent.parent / "config" / "providers.json"


def load_manifest(path: Path = MANIFEST) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def providers(manifest: dict) -> list[dict]:
    return list(manifest.get("providers") or [])


def secret_names(manifest: dict) -> list[str]:
    names: list[str] = []
    for provider in providers(manifest):
        for name in (provider.get("env_var"), *provider.get("extra_env", [])):
            if name and name not in names:
                names.append(name)
    return names


def router_ids(payload: object) -> dict[str, bool]:
    """Normaliza /diagnostics/inventory a {id: configured}."""
    items = payload.get("providers") if isinstance(payload, dict) else payload
    result: dict[str, bool] = {}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        ident = next(
            (item[key] for key in ("id", "provider", "provider_id", "name")
             if isinstance(item.get(key), str)),
            None,
        )
        if ident:
            result[ident] = bool(item.get("configured"))
    return result


def check(manifest: dict, inventory: object) -> list[str]:
    """Compara el inventario vivo contra el manifiesto y devuelve las diferencias."""
    live = router_ids(inventory)
    problems: list[str] = []
    for provider in providers(manifest):
        ident = provider["id"]
        if ident not in live:
            problems.append(f"falta en el Router: {ident}")
        elif live[ident] != bool(provider.get("configured")):
            estado = "configurado" if live[ident] else "sin credencial"
            problems.append(f"estado distinto: {ident} está {estado} en el Router")
    known = {provider["id"] for provider in providers(manifest)}
    for ident, configured in sorted(live.items()):
        if ident not in known and configured:
            problems.append(f"proveedor no declarado: {ident}")
    return problems


def cmd_show(manifest: dict) -> int:
    print(f"Proveedores esperados ({len(providers(manifest))}), "
          f"verificado {manifest.get('verified_at', '?')}:")
    print(f"{'id':<12} {'clave':<28} {'origen':<10} {'estado':<14} prioridad")
    for provider in sorted(providers(manifest), key=lambda p: -int(p.get("priority", 0))):
        estado = "configurado" if provider.get("configured") else "sin credencial"
        print(f"{provider['id']:<12} {provider['env_var']:<28} "
              f"{provider.get('credential_storage', 'env'):<10} {estado:<14} "
              f"{provider.get('priority', '-')}")
    return 0


def cmd_required_secrets(manifest: dict) -> int:
    for name in secret_names(manifest):
        print(name)
    return 0


def cmd_check(manifest: dict, inventory_path: str) -> int:
    inventory = json.loads(Path(inventory_path).read_text(encoding="utf-8"))
    problems = check(manifest, inventory)
    if not problems:
        print("PROVIDERS_DRIFT=none")
        return 0
    for problem in problems:
        print(f"PROVIDERS_DRIFT={problem}")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default=str(MANIFEST))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show", help="tabla de proveedores esperados")
    sub.add_parser("required-secrets", help="nombres de secretos a definir en GitHub")
    check_parser = sub.add_parser("check", help="comparar con /diagnostics/inventory")
    check_parser.add_argument("--inventory", required=True)
    args = parser.parse_args(argv)

    manifest = load_manifest(Path(args.manifest))
    if args.command == "show":
        return cmd_show(manifest)
    if args.command == "required-secrets":
        return cmd_required_secrets(manifest)
    return cmd_check(manifest, args.inventory)


if __name__ == "__main__":
    sys.exit(main())
