#!/bin/sh
set -eu
: "${RESQ_TRUSTED_PROXY_CIDR:=127.0.0.1/32}"
export RESQ_TRUSTED_PROXY_CIDR
envsubst '${RESQ_TRUSTED_PROXY_CIDR}' < /etc/nginx/nginx.conf.template > /etc/nginx/nginx.conf
