# ik_llama.cpp — optimized CPU inference fork
# https://github.com/ikawrakow/ik_llama.cpp
#
# Built with GGML_NATIVE=ON so cmake detects host CPU features at build time.
# Requires building on the target machine (not cross-compiled).

FROM ubuntu:24.04 AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    git cmake build-essential ca-certificates libcurl4-openssl-dev \
    && rm -rf /var/lib/apt/lists/*

ARG IK_LLAMA_COMMIT=bd8c4cde42e7974922c4a43ea3d5232f36090b60

RUN git init /build \
    && git -C /build remote add origin https://github.com/ikawrakow/ik_llama.cpp \
    && git -C /build fetch --depth 1 origin "${IK_LLAMA_COMMIT}" \
    && git -C /build checkout --detach FETCH_HEAD

WORKDIR /build

RUN cmake -B build \
    -DCMAKE_BUILD_TYPE=Release \
    -DGGML_NATIVE=ON \
    -DLLAMA_BUILD_TESTS=OFF \
    -DLLAMA_CURL=ON \
    -DBUILD_SHARED_LIBS=OFF \
    && cmake --build build --config Release --target llama-server -j$(nproc)

# ---- runtime ----
FROM ubuntu:24.04

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 curl libcurl4 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /build/build/bin/llama-server /usr/local/bin/llama-server

EXPOSE 8080

ENTRYPOINT ["llama-server"]
