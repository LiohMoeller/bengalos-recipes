#!/bin/bash
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Copyright (C) 2026 Phosh.mobi e.V.
#
# Prepare systemd-sysupdate transfer files to install a scratch build

set -e

BUCKET=bengalos-scratch
SYSUPDATE_DIR=/usr/lib/sysupdate.d
AWS_ENDPOINT_URL=${AWS_ENDPOINT_URL:-"https://fsn1.your-objectstorage.com"}

function help()
{
    cat <<EOF
Usage: $0 [-H|--hash hash]

Prepare systemd-sysupdate transfer files to install a CI scratch build.
Run this on the device.

  --hash:  The hash identifying the scratch build
EOF
}

while [ -n "$1" ]; do
  case "$1" in
    -h|--help)
        help
        exit 0
        ;;
    -H|--hash)
        shift
        HASH=$1
        ;;
    *)
        help
        exit 1
  esac
  shift
done

if [ -z "${HASH}" ]; then
    echo "No hash given"
    exit 1
fi

if ! [[ "${HASH}" =~ ^[0-9a-f]{64}$ ]]; then
    echo "Invalid hash ${HASH}"
    exit 1
fi

if [ -z "${AWS_ENDPOINT_URL}" ]; then
    echo "Need AWS_ENDPOINT_URL"
    exit 1
fi

URL="${AWS_ENDPOINT_URL}/${BUCKET}/staging/${HASH}/"
DEFINITIONS=$(mktemp -d /tmp/bengalos-scratch.XXXXXX)

cp "${SYSUPDATE_DIR}"/*.transfer "${SYSUPDATE_DIR}"/*.feature "${DEFINITIONS}"
sed -i "s|^Path=https://.*|Path=${URL}|" "${DEFINITIONS}"/*.transfer

echo "📝 Transfer files for ${HASH} are in ${DEFINITIONS}"
echo "To install run:"
echo
echo "  run0 /usr/lib/systemd/systemd-sysupdate --definitions=${DEFINITIONS} --verify=no update"
