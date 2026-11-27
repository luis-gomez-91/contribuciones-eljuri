#!/usr/bin/env bash
# Descarga o actualiza los repos de eljuri y regenera data.js.
# Requiere git, python3 y gh con sesión iniciada.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p .repos

EXCLUIDOS=" academia-moodle-web directa-crm-frontend directa-crm-backend durancity-html-web durancity-evo-patches yallafest-html-web helirent-html-web ecoparq-monorepo pos-backend pos-frontend "

for r in $(gh repo list eljuri --limit 500 --json name --jq '.[].name'); do
  [[ "$EXCLUIDOS" == *" $r "* ]] && continue
  if [ -d ".repos/$r.git" ]; then
    git -C ".repos/$r.git" fetch -q --prune origin '+refs/heads/*:refs/heads/*' || echo "aviso: no se pudo actualizar $r" >&2 &
  else
    git clone -q --bare "https://github.com/eljuri/$r.git" ".repos/$r.git" || echo "aviso: no se pudo clonar $r" >&2 &
  fi
done
wait

python3 extraer.py .repos data.js
