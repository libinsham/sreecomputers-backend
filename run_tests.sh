#!/usr/bin/env bash
# Usage: ./run_tests.sh [test labels]   (defaults to the whole suite, with a fast test-only password hasher)
set -euo pipefail
cd "$(dirname "$0")"
exec python manage.py test "${@:-tests}" --settings=config.settings.testing --noinput
