---
title: Deployment
description: Deploy Trinity in production environments
---

# Deployment

Trinity supports multiple deployment strategies for different environments
and scales.

## Docker

The recommended way to deploy Trinity in production. Multi-stage builds
with CPU and GPU (NVIDIA CUDA, AMD ROCm) variants.

[:octicons-arrow-right-24: Docker deployment](docker.md)

## systemd (Linux)

Run Trinity as a managed system service on Linux servers.

[:octicons-arrow-right-24: systemd setup](systemd.md)

## launchd (macOS)

Register Trinity as a launch agent on macOS.

[:octicons-arrow-right-24: launchd setup](launchd.md)

## API Server

Run Trinity as an OpenAI-compatible HTTP server via `trinity serve`.

[:octicons-arrow-right-24: API server guide](api-server.md)
