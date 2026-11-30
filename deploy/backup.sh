#!/bin/bash
# Bazaning kunlik zaxira nusxasi. Oxirgi 14 kunlik nusxa saqlanadi.
set -e
SRC=/home/deploy/itlinemaktabi_bot/itline.db
DST=/home/deploy/backups
mkdir -p "$DST"
[ -f "$SRC" ] || exit 0
/home/deploy/itlinemaktabi_bot/venv/bin/python - "$SRC" "$DST/itline-$(date +%F).db" <<'PY'
import sqlite3, sys
src, dst = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
src.backup(dst)
dst.close(); src.close()
PY
find "$DST" -name 'itline-*.db' -mtime +14 -delete

# Ovozli tasdiqlar (dalil) — yangi fayllar zaxira papkasiga qo'shib boriladi, hech biri o'chirilmaydi
VOICES=/home/deploy/itlinemaktabi_bot/voices
[ -d "$VOICES" ] && rsync -a "$VOICES/" "$DST/voices/"
