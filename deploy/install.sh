#!/bin/sh
# Build or update observer's Python environment on the CT, as root, from a
# checkout in the current folder: sh deploy/install.sh. Needs uv, and Intel's
# compute runtime for the GPU (see README). The code deploys through land on
# every merge; run this once, and again whenever requirements.txt changes
# (deploy/carrel-start.sh refuses to start until it matches).
set -e
umask 022
export UV_PYTHON_INSTALL_DIR=/opt/observer/python
id observer >/dev/null 2>&1 || useradd --system --home /var/lib/observer --shell /usr/sbin/nologin observer
install -d -m 700 -o observer -g observer /var/lib/observer
install -d -m 755 /opt/observer
[ -d /opt/observer/.venv ] || uv venv -q -p 3.12 /opt/observer/.venv
VIRTUAL_ENV=/opt/observer/.venv uv pip install -q -r requirements.txt
sha256sum requirements.txt | cut -d' ' -f1 > /opt/observer/requirements.sha256
echo "venv ready for requirements $(cut -c1-12 /opt/observer/requirements.sha256)"
