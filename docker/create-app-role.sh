#!/bin/sh
# Runs once, when the database is first created. The app signs in as dakflow_app,
# which cannot bypass row rules; only migrations use the owner role.
set -e
psql -v ON_ERROR_STOP=1 -v pw="$APP_DB_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE dakflow_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :'pw';
SQL
