# Lance par construire.py dans l'image d'Espressif. /projet : le depot, en lecture seule ; /exports : firmware/exports ;
# /build : volume garde d'une fois sur l'autre.
set -e -o pipefail
. "$IDF_PATH/export.sh" > /dev/null 2>&1

construire() {                                              # version, fichiers de reglages
  rm -f "/build/$1/sdkconfig"                               # refait depuis les reglages du depot
  if ! idf.py -C /projet/firmware -B "/build/$1" -D SDKCONFIG="/build/$1/sdkconfig" -D SDKCONFIG_DEFAULTS="$2" build > "/build/$1.log" 2>&1; then
    grep -E "error|FAILED|undefined reference" "/build/$1.log" || tail -n 40 "/build/$1.log"
    exit 1
  fi
  grep "binary size" "/build/$1.log" | tail -n 1
}

rassembler() {                                              # dossier : les quatre fichiers, leur adresse dans la carte, la licence
  mkdir -p "$1"
  cp "$IDF_PATH/LICENSE" "$1/LICENCE_ESP-IDF.txt"
  cd /build/esp32
  cp bootloader/bootloader.bin partition_table/partition-table.bin ota_data_initial.bin qlocktwo.bin "$1"
  sed 's#bootloader/##; s#partition_table/##; s/flash_\(mode\|freq\|size\)/flash-\1/g' flash_args > "$1/flash_args"
}

case $1 in
  essayer)
    construire emulateur "sdkconfig.defaults;sdkconfig.emulateur"
    python3 -m venv /build/venv
    /build/venv/bin/pip install -q --disable-pip-version-check bumble==0.0.236 esptool==5.7.0 websockets==17.4
    /build/venv/bin/python -u /projet/firmware/tests/emulateur.py /build/emulateur "${@:2}" 2>&1 | grep --line-buffered -v "^WARNING: Deprecated"
    ;;
  comparer)
    construire esp32 sdkconfig.defaults
    rm -rf /build/exports
    rassembler /build/exports
    diff -rq /build/exports /exports && echo "firmware/exports : a jour"
    ;;
  construire)
    construire esp32 sdkconfig.defaults
    rassembler /exports
    chown "$OWNER" /exports/*
    ;;
esac
