#!/bin/sh
# Apply migrations, optionally load the demo salon, then start the server.
set -eu

python manage.py migrate --noinput

if [ "${SEED_DEMO:-0}" = "1" ]; then
  # Only seeds an empty database; existing data is left alone.
  python manage.py seed_demo || echo "seed_demo skipped (data already present)"
fi

exec "$@"
