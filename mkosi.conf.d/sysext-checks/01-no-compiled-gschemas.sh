#!/bin/bash

# A compiled schema cache in a sysext hides the one of the base image. This
# would break the graphical sesssion.

set -e

COMPILED_SCHEMAS=/usr/share/glib-2.0/schemas/gschemas.compiled

if [ -e "${BUILDROOT}${COMPILED_SCHEMAS}" ]; then
  echo "Sysext must not contain ${COMPILED_SCHEMAS}" >&2
  exit 1
fi
