#!/usr/bin/env bash
# Chromium's runtime libraries for WSL without sudo: download the Ubuntu packages and
# unpack them (not install) into demo/recording/.libs. Run once; re-run if it's deleted.
# Then: export LD_LIBRARY_PATH="$PWD/demo/recording/.libs/usr/lib/x86_64-linux-gnu"
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p .libs/debs
cd .libs/debs
apt-get download libnss3 libnspr4 libasound2t64 2>/dev/null || apt-get download libnss3 libnspr4 libasound2
for deb in *.deb; do dpkg -x "$deb" ..; done
echo "Libraries in $(cd .. && pwd)/usr/lib/x86_64-linux-gnu"
