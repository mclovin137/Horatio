#!/usr/bin/env bash
# Vulnerabilidades em dependências Python e npm pela base OSV, sem chave externa. Reprova severidade alta ou crítica.
set -euo pipefail
saida=$(mktemp)
trap 'rm -f "$saida"' EXIT
rc=0
docker run --rm -v "$PWD:/src:ro" ghcr.io/google/osv-scanner:v2.8.1 scan source -r --format json /src > "$saida" || rc=$?
[ "$rc" -le 1 ] || { echo "osv-scanner falhou (rc=$rc)" >&2; exit "$rc"; }
python3 -I - "$saida" <<'PY'
import json, sys
achados = [(p["package"]["name"], p["package"]["version"], g["ids"], float(g.get("max_severity") or 0))
           for r in json.load(open(sys.argv[1])).get("results", []) for p in r["packages"] for g in p.get("groups", [])]
for a in achados:
    print(*a)
# Sem nota publicada conta como alta: ausência de nota não prova baixo risco.
graves = [a for a in achados if a[3] >= 7 or a[3] == 0]
print(f"{len(achados)} vulnerabilidade(s), {len(graves)} grave(s)")
sys.exit(1 if graves else 0)
PY
