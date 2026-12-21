#!/bin/sh
set -eu
ollama serve &
server=$!
trap 'kill "$server" 2>/dev/null || true' INT TERM EXIT
export OLLAMA_HOST=http://[::1]:11434
until ollama list >/dev/null 2>&1; do
    kill -0 "$server"
    sleep 1
done
ollama pull qwen2.5:0.5b
wait "$server"
