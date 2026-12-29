#!/usr/bin/env bash
# OmniCreator Studio — macOS Desktop Launcher
# Starts the local Streamlit app on port 8501 (if not already running) and opens it in the browser.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="${OMNICREATOR_REPO_DIR:-$SCRIPT_DIR}"
PORT="${OMNICREATOR_PORT:-8501}"
URL="http://localhost:${PORT}"
HEALTH_URL="http://127.0.0.1:${PORT}/_stcore/health"
LOG_FILE="${REPO_DIR}/storage/omni_studio_launcher.log"
PID_FILE="${REPO_DIR}/storage/omni_studio_launcher.pid"

export PATH="${REPO_DIR}/.venv/bin:/opt/homebrew/bin:/usr/local/bin:${HOME}/.local/node/bin:${HOME}/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"
if [[ -z "${FLOW_MCP_CHROME:-}" ]] && [[ -x "${HOME}/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" ]]; then
  export FLOW_MCP_CHROME="${HOME}/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
fi

# Configure macOS CA bundle for Python 3.14 urllib / google-auth / requests
if [[ -x "${REPO_DIR}/.venv/bin/python" ]]; then
  CERT_FILE="$("${REPO_DIR}/.venv/bin/python" -c 'import certifi; print(certifi.where())' 2>/dev/null || true)"
  if [[ -n "${CERT_FILE}" ]] && [[ -f "${CERT_FILE}" ]]; then
    export SSL_CERT_FILE="${CERT_FILE}"
    export REQUESTS_CA_BUNDLE="${CERT_FILE}"
  fi
fi

# 1. Start local flow-mcp background owner if installed and not already listening on 8787
FLOW_DIR="${HOME}/flow-mcp"
NODE_BIN="${HOME}/.local/node/bin/node"
if [[ ! -x "${NODE_BIN}" ]]; then
  NODE_BIN="$(command -v node || true)"
fi
if [[ -f "${FLOW_DIR}/dist/studio.js" ]] && [[ -n "${NODE_BIN}" ]] && [[ -x "${NODE_BIN}" ]]; then
  mkdir -p "${HOME}/.flow-mcp"
  if ! /usr/bin/curl -fsS --max-time 1 "http://127.0.0.1:8787/api/health" >/dev/null 2>&1; then
    nohup "${NODE_BIN}" "${FLOW_DIR}/dist/studio.js" </dev/null >> "${HOME}/.flow-mcp/studio.log" 2>&1 &
  fi
fi

notify_mac() {
  local title="$1"
  local msg="$2"
  /usr/bin/osascript -e "display notification \"${msg//\"/\\\"}\" with title \"${title//\"/\\\"}\"" >/dev/null 2>&1 || true
}

alert_mac() {
  local msg="$1"
  /usr/bin/osascript -e "display alert \"OmniCreator Studio\" message \"${msg//\"/\\\"}\" as critical" >/dev/null 2>&1 || true
}

is_healthy() {
  /usr/bin/curl -fsS --max-time 2 "${HEALTH_URL}" >/dev/null 2>&1
}

if [[ ! -d "${REPO_DIR}" ]] || [[ ! -f "${REPO_DIR}/app.py" ]]; then
  alert_mac "Could not locate OmniCreator Studio at ${REPO_DIR}."
  exit 1
fi

mkdir -p "${REPO_DIR}/storage"

if is_healthy; then
  notify_mac "OmniCreator Studio" "Opening running Studio at ${URL}"
  /usr/bin/open "${URL}"
  exit 0
fi

STREAMLIT_BIN="${REPO_DIR}/.venv/bin/streamlit"
if [[ ! -x "${STREAMLIT_BIN}" ]]; then
  STREAMLIT_BIN="$(command -v streamlit || true)"
fi

if [[ -z "${STREAMLIT_BIN}" ]] || [[ ! -x "${STREAMLIT_BIN}" ]]; then
  alert_mac "Streamlit virtualenv not found at ${REPO_DIR}/.venv/bin/streamlit. Please activate the venv and install requirements."
  exit 1
fi

cd "${REPO_DIR}"
{
  echo ""
  echo "=== [$(date '+%Y-%m-%d %H:%M:%S')] Launching OmniCreator Studio on port ${PORT} ==="
} >> "${LOG_FILE}"

notify_mac "OmniCreator Studio" "Starting local Studio server on port ${PORT}..."

nohup "${STREAMLIT_BIN}" run "${REPO_DIR}/app.py" \
  --server.port "${PORT}" \
  --server.address 127.0.0.1 \
  --server.headless true \
  --browser.gatherUsageStats false \
  >> "${LOG_FILE}" 2>&1 </dev/null &
SERVER_PID=$!
echo "${SERVER_PID}" > "${PID_FILE}"

READY=0
for _ in $(seq 1 40); do
  if is_healthy; then
    READY=1
    break
  fi
  if ! kill -0 "${SERVER_PID}" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

if [[ "${READY}" -eq 1 ]]; then
  notify_mac "OmniCreator Studio" "Ready at ${URL}"
  /usr/bin/open "${URL}"
  exit 0
fi

alert_mac "OmniCreator Studio failed to start on port ${PORT}. Check log: ${LOG_FILE}"
exit 1
