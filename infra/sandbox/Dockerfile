# Attestra audit sandbox: the image every audit container runs (ADR-0006).
# Scanners are baked in at build time; at run time the container has no network.
FROM python:3.12-slim

ARG GITLEAKS_VERSION=8.24.0
ARG SEMGREP_VERSION=1.110.0

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates curl \
 && pip install --no-cache-dir "semgrep==${SEMGREP_VERSION}" "setuptools<81" \
 && curl -fsSL "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" \
    | tar -xz -C /usr/local/bin gitleaks \
 && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home --shell /usr/sbin/nologin sandbox

ENV SEMGREP_SEND_METRICS=off SEMGREP_ENABLE_VERSION_CHECK=0 HOME=/tmp
USER 10001
WORKDIR /work
