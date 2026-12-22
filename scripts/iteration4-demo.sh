#!/usr/bin/env bash
# Run with bash scripts/iteration4-demo.sh from the Ubuntu checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
python_bin=${MOVIELENS_ML_PYTHON:-.venv-ml/bin/python}
if [[ ! -x "$python_bin" ]]; then
  echo "Missing $python_bin. Use the Ubuntu checkout with the iteration 2 virtualenv." >&2
  exit 1
fi
probe=$(mktemp --suffix=.mts)
trap 'rm -f "$probe"' EXIT
echo 'const n: number = 1;' > "$probe"
if ! node "$probe" >/dev/null 2>&1; then
  echo 'PTC requires Node with native TypeScript support. If using nvm, run: nvm install 24 && nvm use 24' >&2
  exit 1
fi
rm -f "$probe"
trap - EXIT
"$python_bin" ml-analysis/iteration4_harness.py --help >/dev/null
prepared=artifacts/iteration4/prepared
if [[ ! -f "$prepared/profiles.npz" || ! -f "$prepared/split-manifest.json" ]]; then
  echo 'Preparing iteration 4 profiles from local cleaned data...'
  "$python_bin" ml-analysis/iteration4.py prepare
fi
bash ./mvnw -pl web-app -am test package
if [[ -z "${LLM_API_KEY:-}" && -z "${DEEPSEEK_API_KEY:-}" ]]; then
  read -rsp 'API Key (hidden): ' LLM_API_KEY
  echo
  export LLM_API_KEY
fi
echo 'Open http://localhost:18080/iteration4.html and use the PIN printed at startup.'
exec java -jar web-app/target/web-app-0.1.0-SNAPSHOT.jar --movielens.demo.enabled=true
