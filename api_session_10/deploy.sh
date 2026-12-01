#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -ne 1 || -z "$1" || "$1" == -* ]]; then
  echo "Usage: $0 ghcr.io/owner/repository:commit-sha" >&2
  exit 2
fi

image="$1"
container_name="${CONTAINER_NAME:-api-session-10}"
host_port="${HOST_PORT:-8000}"
backup_name="${container_name}-rollback-$(date +%s)-$$"
previous_saved=false
previous_running=false
candidate_attempted=false

if [[ ! "$container_name" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]]; then
  echo "CONTAINER_NAME is not a valid Docker container name." >&2
  exit 2
fi
if [[ ! "$host_port" =~ ^[0-9]{1,5}$ ]] || (( 10#$host_port < 1 || 10#$host_port > 65535 )); then
  echo "HOST_PORT must be between 1 and 65535." >&2
  exit 2
fi
host_port="$((10#$host_port))"

command -v docker >/dev/null
command -v curl >/dev/null

# Pull before touching the current application.
docker pull "$image"

rollback() {
  local exit_code="$1"
  trap - ERR INT TERM
  set +e
  echo "Deployment failed; restoring the previous container." >&2
  if [[ "$candidate_attempted" == true ]]; then
    docker container logs --tail 50 "$container_name" >&2
    docker container rm -f "$container_name"
  fi
  if [[ "$previous_saved" == true ]]; then
    if docker container rename "$backup_name" "$container_name"; then
      if [[ "$previous_running" == true ]]; then
        docker container start "$container_name" || echo "Automatic restart failed; inspect $container_name on the VM." >&2
      fi
    else
      echo "Automatic restore failed; previous container retained as $backup_name." >&2
    fi
  fi
  exit "$exit_code"
}

trap 'rollback $?' ERR
trap 'rollback 130' INT
trap 'rollback 143' TERM

# A failed Docker query must not be mistaken for an absent container.
# Escape dots because the Docker name filter is a regular expression.
name_filter="${container_name//./\\.}"
existing_name="$(docker container ls -a --filter "name=^/${name_filter}$" --format '{{.Names}}')"
if [[ "$existing_name" == "$container_name" ]]; then
  previous_running="$(docker container inspect --format '{{.State.Running}}' "$container_name")"
  docker container rename "$container_name" "$backup_name"
  previous_saved=true
  if [[ "$previous_running" == true ]]; then
    docker container stop "$backup_name"
  fi
fi

candidate_attempted=true
docker run -d --name "$container_name" --restart unless-stopped \
  -p "${host_port}:8000" "$image"

ready=false
for ((attempt = 1; attempt <= 20; attempt++)); do
  status="$(curl --silent --output /dev/null --write-out '%{http_code}' \
    --connect-timeout 1 --max-time 2 "http://127.0.0.1:${host_port}/healthz" || true)"
  if [[ "$status" == 200 ]]; then
    ready=true
    break
  fi
  sleep 1
done

if [[ "$ready" != true ]]; then
  echo "GET /healthz did not return HTTP 200 after 20 attempts." >&2
  rollback 1
fi

trap - ERR INT TERM
if [[ "$previous_saved" == true ]]; then
  if ! docker container rm "$backup_name"; then
    echo "Deployment succeeded; remove stopped backup $backup_name when convenient." >&2
  fi
fi
echo "Deployed $image; GET /healthz returned HTTP 200 on port $host_port."
