FROM ghcr.io/anomalyco/opencode

RUN apk add --no-cache git ca-certificates \
 && git config --system --add safe.directory '*'
