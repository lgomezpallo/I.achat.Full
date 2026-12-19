#!/bin/bash
# Se ejecuta en la VM Oracle por SSH (usuario ubuntu, con sudo -n).
#
# 1. Busca la URL y el token de Router sin imprimir sus valores.
# 2. Hace un pedido real con stream=true y mide cuándo llega cada pedazo.
# 3. Solo si los pedazos llegan separados en el tiempo, activa
#    IACHAT_ROUTER_STREAM=1 y reinicia IAchat.
#
# Para revertir:
#   sudo rm -f /etc/systemd/system/iachat.service.d/30-router-stream.conf
#   sudo systemctl daemon-reload && sudo systemctl restart iachat

set -u

envfile=""
for candidate in /etc/iachat-router.env /etc/iachat/router.env /etc/router-iachat.env; do
  if sudo -n test -r "$candidate" 2>/dev/null; then
    envfile="$candidate"
    break
  fi
done
if [ -z "$envfile" ]; then
  echo "STREAM_ACTIVATE_RESULT=failed reason=router_env_missing"
  exit 1
fi
echo "ROUTER_ENV_FILE_USED=$envfile"

router_url="$(sudo -n sed -n 's/^[[:space:]]*\(export[[:space:]]*\)\?ROUTER_URL=//p' "$envfile" | tail -1 | tr -d "\"'")"
if [ -z "$router_url" ]; then
  router_url="$(sudo -n systemctl show iachat -p Environment --value 2>/dev/null | tr ' ' '\n' | sed -n 's/^ROUTER_URL=//p' | tail -1 | tr -d "\"'")"
fi
router_url="${router_url:-http://127.0.0.1:8010}"

token=""
for name in ROUTER_TOKEN ROUTER_IACHAT_TOKEN IACHAT_ROUTER_TOKEN; do
  token="$(sudo -n sed -n "s/^[[:space:]]*\(export[[:space:]]*\)\?${name}=//p" "$envfile" | tail -1 | tr -d "\"'")"
  if [ -n "$token" ]; then
    echo "ROUTER_TOKEN_VAR=$name"
    break
  fi
done
if [ -z "$token" ]; then
  echo "STREAM_ACTIVATE_RESULT=failed reason=router_token_missing"
  exit 1
fi
echo "ROUTER_URL_SET=1"

probe_out="$(mktemp)"
trap 'rm -f "$probe_out"' EXIT

ROUTER_URL="$router_url" ROUTER_TOKEN="$token" python3 - >"$probe_out" 2>&1 <<'PY'
import http.client, json, os, time, urllib.parse

url = urllib.parse.urlparse(os.environ["ROUTER_URL"])
path = (url.path.rstrip("/") or "") + "/route"
body = json.dumps({
    "task": "saludo",
    "conversation": [{"role": "user", "content": "Contá del uno al diez, separado por comas."}],
    "required_capabilities": ["chat"],
    "images": [],
    "application_name": "iachat",
    "stream": True,
}).encode()

conn = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=120)
start = time.monotonic()
conn.request("POST", path, body=body, headers={
    "Authorization": "Bearer " + os.environ["ROUTER_TOKEN"],
    "Accept": "text/event-stream",
    "Content-Type": "application/json",
})
resp = conn.getresponse()
ctype = resp.getheader("content-type", "") or ""
status = resp.status
arrivals, pieces, done, reason = [], 0, False, None
buf = b""
while True:
    chunk = resp.read1(4096) if hasattr(resp, "read1") else resp.read(4096)
    if not chunk:
        break
    arrivals.append(time.monotonic() - start)
    buf += chunk
    while b"\n" in buf:
        line, _, buf = buf.partition(b"\n")
        line = line.strip()
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if not data or data == b"[DONE]":
            continue
        try:
            payload = json.loads(data)
        except ValueError:
            continue
        if isinstance(payload.get("delta"), str) and payload["delta"]:
            pieces += 1
        if payload.get("done") is True:
            done = True
            reason = payload.get("finish_reason")
        if payload.get("ok") is False:
            print("SSE_ERROR_EVENT=1")

sse = "text/event-stream" in ctype.lower()
elapsed = arrivals[-1] if arrivals else 0.0
spread = (arrivals[-1] - arrivals[0]) if len(arrivals) > 1 else 0.0
print("SSE_HTTP_STATUS=%d" % status)
print("SSE_CONTENT_TYPE=%s" % ("ok" if sse else "other"))
print("SSE_CHUNKS=%d" % len(arrivals))
print("SSE_PIECES=%d" % pieces)
print("SSE_DONE=%s" % ("1" if done else "0"))
print("SSE_FINISH_REASON=%s" % (reason or "missing"))
print("SSE_ELAPSED_S=%.2f" % elapsed)
print("SSE_SPREAD_S=%.2f" % spread)
ok = status == 200 and sse and pieces >= 2 and done and (spread > 0.5 or elapsed < 2.0)
print("SSE_RESULT=%s" % ("streaming" if ok else "not_streaming"))
PY

cat "$probe_out"
if ! grep -q '^SSE_RESULT=streaming$' "$probe_out"; then
  echo "STREAM_ACTIVATE_RESULT=failed reason=router_not_streaming"
  exit 1
fi

# Diagnóstico: ¿Router entrega un texto largo cuando el usuario lo pide?
long_out="$(mktemp)"
ROUTER_URL="$router_url" ROUTER_TOKEN="$token" python3 - >"$long_out" 2>&1 <<'PY'
import http.client, json, os, time, urllib.parse

url = urllib.parse.urlparse(os.environ["ROUTER_URL"])
path = (url.path.rstrip("/") or "") + "/route"
body = json.dumps({
    "task": "Escribí una guía orientativa de la historia de Pink Floyd en más de 1000 líneas.",
    "context": "Instrucción de IAchat: respondé en el mismo idioma que el último mensaje del usuario.",
    "conversation": [],
    "required_capabilities": ["chat"],
    "images": [],
    "application_name": "iachat",
    "stream": True,
}).encode()
conn = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=150)
start = time.monotonic()
conn.request("POST", path, body=body, headers={
    "Authorization": "Bearer " + os.environ["ROUTER_TOKEN"],
    "Accept": "text/event-stream",
    "Content-Type": "application/json",
})
resp = conn.getresponse()
status = resp.status
text, done, reason, pieces, meta_keys = [], False, None, 0, set()
buf = b""
while True:
    try:
        chunk = resp.read1(4096)
    except Exception:
        break
    if not chunk:
        break
    buf += chunk
    while b"\n" in buf:
        line, _, buf = buf.partition(b"\n")
        line = line.strip()
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if not data or data == b"[DONE]":
            continue
        try:
            payload = json.loads(data)
        except ValueError:
            continue
        if isinstance(payload.get("delta"), str):
            text.append(payload["delta"])
            if payload["delta"]:
                pieces += 1
        if payload.get("done") is True:
            done = True
            reason = payload.get("finish_reason")
        for key in ("provider", "model", "task_type", "route"):
            if isinstance(payload.get(key), str) and payload[key]:
                meta_keys.add(key + "=" + payload[key][:60])
joined = "".join(text)
print("LONG_HTTP_STATUS=%d" % status)
print("LONG_PIECES=%d" % pieces)
print("LONG_CHARS=%d" % len(joined))
print("LONG_LINES=%d" % len(joined.splitlines()))
print("LONG_DONE=%s" % ("1" if done else "0"))
print("LONG_FINISH_REASON=%s" % (reason or "missing"))
print("LONG_ELAPSED_S=%.2f" % (time.monotonic() - start))
for item in sorted(meta_keys):
    print("LONG_META=" + item)
print("LONG_HEAD=" + joined[:160].replace("\n", " "))
print("LONG_TAIL=" + joined[-160:].replace("\n", " "))
PY
cat "$long_out"

dropin=/etc/systemd/system/iachat.service.d/30-router-stream.conf
port="$(sudo -n systemctl show iachat -p ExecStart --value 2>/dev/null | grep -oE -- '--port[ =][0-9]+' | grep -oE '[0-9]+' | head -1)"
port="${port:-8001}"
echo "IACHAT_PORT=$port"

sudo -n install -d -m 755 /etc/systemd/system/iachat.service.d
printf '[Service]\nEnvironment=IACHAT_ROUTER_STREAM=1\n' | sudo -n tee "$dropin" >/dev/null
sudo -n chmod 644 "$dropin"
sudo -n systemctl daemon-reload
sudo -n systemctl restart iachat
for _ in $(seq 1 25); do
  if sudo -n systemctl is-active --quiet iachat 2>/dev/null \
      && curl -fsS --max-time 3 "http://127.0.0.1:$port/health" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "IACHAT_ACTIVE=$(sudo -n systemctl is-active iachat 2>/dev/null || echo unknown)"
echo "IACHAT_HEALTH=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$port/health" 2>/dev/null || echo 000)"
env_shown="$(sudo -n systemctl show iachat -p Environment --value 2>/dev/null | tr ' ' '\n' | grep -c '^IACHAT_ROUTER_STREAM=1$')"
echo "IACHAT_STREAM_ENV_SET=$([ "${env_shown:-0}" -ge 1 ] && echo 1 || echo 0)"
if [ "${env_shown:-0}" -lt 1 ] || [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$port/health" 2>/dev/null || echo 000)" != "200" ]; then
  echo "STREAM_ACTIVATE_RESULT=failed reason=restart_unhealthy"
  exit 1
fi
echo "STREAM_ACTIVATE_RESULT=done streaming=1"
