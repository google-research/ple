#!/usr/bin/env bash
# Start the kit's model proxy on the VM (owner: P1). Serves the google-cloud/<id>
# models on http://localhost:4000 from Vertex AI, using the VM's own service
# account, so no key file is needed. Run from the root of the repo.
set -euo pipefail
set -a
# shellcheck disable=SC1091
source "$HOME/ple-local.env"
set +a
exec kit/model_proxy/start.sh
