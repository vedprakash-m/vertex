#!/usr/bin/env sh
set -eu

REPO_ROOT=$(git rev-parse --show-toplevel)
cd "$REPO_ROOT"

python scripts/check_backlog_citations.py \
  specs/vertex-prd.md \
  specs/vertex-tech-spec.md \
  specs/vertex-ux-spec.md
