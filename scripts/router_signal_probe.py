"""Prueba mínima de la señal de corte del Router.

Se ejecuta con el intérprete del propio Router, sobre una copia en etapa, para
verificar que el parche instalado normaliza el motivo real de finalización de
los tres formatos de proveedor que usa el servicio.
"""

from __future__ import annotations

import sys

from router.client import finish_reason_from, is_truncated

CASOS = [
    ({"choices": [{"finish_reason": "length"}]}, "length"),
    ({"choices": [{"finish_reason": "stop"}]}, "stop"),
    ({"choices": [{"finish_reason": "tool_calls"}]}, "tool_calls"),
    ({"stop_reason": "max_tokens"}, "length"),
    ({"stop_reason": "end_turn"}, "end_turn"),
    ({"candidates": [{"finishReason": "MAX_TOKENS"}]}, "length"),
    ({"candidates": [{"finishReason": "STOP"}]}, "stop"),
    ({}, None),
]


def main() -> int:
    fallos = []
    for crudo, esperado in CASOS:
        obtenido = finish_reason_from(crudo)
        if obtenido != esperado:
            fallos.append(f"{crudo} -> {obtenido!r} (esperaba {esperado!r})")
    if is_truncated("stop") or not is_truncated("length"):
        fallos.append("is_truncated no distingue corte de final normal")
    for fallo in fallos:
        print(f"PRUEBA_SENAL_CASO_FALLO={fallo}")
    if fallos:
        print("PRUEBA_SENAL=fallo")
        return 1
    print(f"PRUEBA_SENAL=ok casos={len(CASOS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
