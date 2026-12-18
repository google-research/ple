#!/usr/bin/env bash
# One-time setup of a Google Cloud VM for running the PLE dev set (owner: P1).
# Run ON THE VM (Ubuntu 24.04, x86_64) after `gcloud compute ssh`:
#
#   curl -fsSL https://raw.githubusercontent.com/internhackproject/ple/main/ple-core/scripts/vm_setup.sh | bash
#
# Installs Docker, uv and Harbor, clones our repo, and writes ~/ple-local.env
# (you fill in the HF token afterwards). Safe to run twice.
set -euo pipefail

if [ "$(uname -m)" != "x86_64" ]; then
  echo "This VM is $(uname -m); PLE tasks need x86_64 (linux/amd64)." >&2
  exit 1
fi

echo "== Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo usermod -aG docker "$USER"

echo "== uv and Harbor"
if ! command -v uv >/dev/null && [ ! -x "$HOME/.local/bin/uv" ]; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"
uv tool install harbor==0.20.0 --with websockets
grep -q '.local/bin' "$HOME/.bashrc" || echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"

echo "== Repo"
if [ ! -d "$HOME/ple" ]; then
  git clone https://github.com/internhackproject/ple.git "$HOME/ple"
else
  git -C "$HOME/ple" pull --ff-only
fi

echo "== ~/ple-local.env"
if [ ! -f "$HOME/ple-local.env" ]; then
  PROJECT=$(curl -s -H "Metadata-Flavor: Google" \
    http://metadata.google.internal/computeMetadata/v1/project/project-id || true)
  umask 077
  cat > "$HOME/ple-local.env" <<EOF
# Local-only settings for PLE runs on this VM. Never commit this file.
HF_TOKEN=
# The google-cloud/<id> models through kit/model_proxy (Vertex AI, billed to this project):
VERTEXAI_PROJECT=${PROJECT}
MODEL_PROXY_KEY=$(openssl rand -hex 24)
MODEL_PROXY_URL=http://localhost:4000
EOF
fi

cat <<'EOF'

Done. Next:
  1. Log out and back in (so Docker works without sudo):  exit   then ssh again
  2. Put your Hugging Face token in ~/ple-local.env:       nano ~/ple-local.env
  3. Start the model proxy (keep it running):              cd ~/ple && ple-core/scripts/vm_proxy.sh
  4. In a second SSH window, run tasks:                    see ple-core/docs/GCP_VM.md
EOF
