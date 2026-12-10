# The release bundle: the Python package, the page and the pinned requirements
# under /release, nothing else. The CT has no Docker; ship copies /release into
# the land release and deploy/carrel-start.sh runs it with the venv that
# deploy/install.sh built.
FROM scratch
COPY observer /release/observer
COPY web /release/web
COPY requirements.txt /release/requirements.txt
