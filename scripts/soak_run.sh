#!/usr/bin/env bash
# Aegis soak test harness (dry-run only).
# - Activates venv, runs agent in dry-run with watchdog.
# - Collects health snapshots and captures clean shutdown on INT/TERM.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_ROOT="${ROOT_DIR}/logs"
TS="$(date +"%Y%m%d-%H%M%S")"
RUN_DIR="${LOG_ROOT}/soak-${TS}"
mkdir -p "${RUN_DIR}"

VENV_DIR="${ROOT_DIR}/venv"
PYTHON_BIN="${VENV_DIR}/bin/python"

if [[ ! -x "${PYTHON_BIN}" ]]; then
  echo "Virtualenv not found at ${VENV_DIR}. Run setup.sh first." >&2
  exit 1
fi

duration_hours="${1:-6}"  # default 6 hours
duration_sec=$((duration_hours * 3600))
start_ts=$(date +%s)
end_ts=$((start_ts + duration_sec))

agent_pid=""

cleanup() {
  echo "[soak] stopping agent..."
  if [[ -n "${agent_pid}" ]] && kill -0 "${agent_pid}" 2>/dev/null; then
    kill "${agent_pid}" 2>/dev/null || true
    wait "${agent_pid}" 2>/dev/null || true
  fi
  echo "[soak] capturing final health snapshot..."
  "${PYTHON_BIN}" "${ROOT_DIR}/main.py" --health >"${RUN_DIR}/health-final.json" || true
  echo "[soak] done."
}
trap cleanup INT TERM

echo "[soak] starting dry-run agent with watchdog for ${duration_hours}h"
LOGFILE="${RUN_DIR}/agent.log"
("${PYTHON_BIN}" "${ROOT_DIR}/main.py" --run --dry-run --watchdog >"${LOGFILE}" 2>&1) &
agent_pid=$!

snapshot_idx=0
while true; do
  now=$(date +%s)
  if (( now >= end_ts )); then
    echo "[soak] duration reached; initiating shutdown."
    break
  fi
  sleep 300  # snapshot every 5 minutes
  snap_path="${RUN_DIR}/health-${snapshot_idx}.json"
  "${PYTHON_BIN}" "${ROOT_DIR}/main.py" --health >"${snap_path}" || true
  snapshot_idx=$((snapshot_idx + 1))
done

cleanup
