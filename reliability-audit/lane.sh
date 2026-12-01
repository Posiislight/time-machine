#!/bin/bash
# usage: lane.sh <lane> store|tunnel|tm
Q="$(cd "$(dirname "$0")" && pwd)"; L=$1; cd "$Q"; set -a; . ./env.qa; set +a
SP=$((8870+L)); TP=$((8865+L)); mkdir -p "$Q/tmdata$L"
case $2 in
 store) STORE_DATA="$Q/qa-store-$L.json" STORE_ADMIN_TOKEN="$STORE_TOKEN" QA_STORE_PORT=$SP exec python -u run_store.py > logs/store$L.log 2>&1;;
 tunnel) exec "/c/Program Files (x86)/cloudflared/cloudflared" tunnel --no-autoupdate --url http://127.0.0.1:$SP > logs/tunnel$L.log 2>&1;;
 tm) cd /c/Users/adele/time-machine; NO_BROWSER=1 TIME_MACHINE_PORT=$TP TIME_MACHINE_DATA="$Q/tmdata$L" TIME_MACHINE_CONNECTIONS="$Q/connections.json" TIME_MACHINE_TOKEN="$TM_TOKEN" STORE_URL=http://127.0.0.1:$SP STORE_ADMIN_TOKEN="$STORE_TOKEN" exec python -u server.py > "$Q/logs/tm$L.log" 2>&1;;
esac
