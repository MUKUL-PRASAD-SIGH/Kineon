#!/bin/sh
set -eu
export KINEON_BOOTSTRAP_PASSWORD="$(cat /run/secrets/control_db_password)"
psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv kineon_password KINEON_BOOTSTRAP_PASSWORD
CREATE ROLE kineon LOGIN PASSWORD :'kineon_password';
ALTER DATABASE kineon OWNER TO kineon;
REVOKE CONNECT ON DATABASE kineon FROM PUBLIC;
SQL
unset KINEON_BOOTSTRAP_PASSWORD
