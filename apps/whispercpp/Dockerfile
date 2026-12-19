FROM ubuntu:24.04

ARG WHISPER_VERSION=v1.9.1
ARG WHISPER_ARCHIVE=whisper-bin-ubuntu-x64.tar.gz
ARG WHISPER_SHA256=f3bf3b4369a99b54665b0f19b88483b30de27f25963b0414235dea03198515c5

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl libstdc++6 libgomp1 wget \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN curl -fsSL "https://github.com/ggml-org/whisper.cpp/releases/download/${WHISPER_VERSION}/${WHISPER_ARCHIVE}" -o /tmp/whisper.tar.gz \
    && echo "${WHISPER_SHA256}  /tmp/whisper.tar.gz" | sha256sum -c - \
    && tar -xzf /tmp/whisper.tar.gz -C /app --strip-components=1 \
    && rm /tmp/whisper.tar.gz \
    && chmod +x /app/whisper-server

ENV LD_LIBRARY_PATH=/app
ENTRYPOINT ["/app/whisper-server"]
