# ESP32-S3 build image: Ubuntu base + PlatformIO Core (pip-pinned).
# Shares the base layer with cellbridge/fw; ESP toolchain lands in a named
# volume (~/.platformio) so the image itself stays small.
FROM public.ecr.aws/docker/library/ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    PLATFORMIO_CORE_DIR=/opt/platformio

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    git \
    python3 \
    python3-pip \
    python3-venv \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --no-cache-dir --break-system-packages \
    platformio==6.1.18

WORKDIR /work
