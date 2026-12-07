#!/bin/sh
set -e

echo "Applying POLAR OPS database migrations..."
python manage.py migrate --noinput

echo "Collecting static assets..."
python manage.py collectstatic --noinput

if [ "${AUTO_SEED_DEMO:-false}" = "true" ]; then
  echo "Seeding fictional academic demonstration dataset..."
  python manage.py seed_polar_ops
fi

exec "$@"
