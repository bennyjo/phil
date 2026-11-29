# Phil at one release, runnable offline: the protected core, config, strategy
# and journal at that tag, so anyone can rebuild the score report from the
# ledger the release carries. .github/workflows/container.yml builds and
# smoke-tests it on pull requests and publishes it to ghcr.io on a v* tag.
#
#   docker run --rm ghcr.io/bennyjo/phil:<tag>                     # score report
#   docker run --rm ghcr.io/bennyjo/phil:<tag> core/score.py --json
#
# Build from the repository root: the build context is the whole checkout, and
# Dockerfile.dockerignore next to this file lets in only the license, the
# README and those four folders.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

RUN useradd --create-home --uid 10001 phil
WORKDIR /phil
COPY . .
USER phil
ENV PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python3"]
CMD ["core/score.py", "--skip-mtm"]
