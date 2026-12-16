#!/usr/bin/env bash
set -euo pipefail
[ -f .env ] && set -a && . ./.env && set +a

export MONGO_URI="mongodb://${MONGO_ROOT_USER}:${MONGO_ROOT_PASSWORD}@mongo1:27017,mongo2:27017,mongo3:27017/?replicaSet=rs0&authSource=admin"
export REDIS_URL="redis://:${REDIS_PASSWORD}@localhost:6379/0"

R=docs/rapport/resultats
mkdir -p "$R"

python3 scripts/panne.py status                | tee "$R/E3_E7_status.txt"
python3 scripts/panne.py stale                 | tee "$R/E4_lecture_perimee.txt"
python3 scripts/panne.py failover --w 1        | tee "$R/E4_panne_w1.txt"
python3 scripts/panne.py failover --w majority | tee "$R/E4_panne_wmajority.txt"
pytest -s -q tests/test_concurrence.py         | tee "$R/E5_concurrence.txt"
python3 scripts/bench.py                       | tee "$R/E8_index.txt"
