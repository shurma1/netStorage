FROM ubuntu:24.04 AS windows
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    ca-certificates curl gcc-mingw-w64-x86-64 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY client-windows/loopback.c .
RUN x86_64-w64-mingw32-gcc -std=c17 -Wall -Wextra -Werror -Os -s -municode \
    -o netstorage-loopback.exe loopback.c -lsetupapi -lnewdev
RUN curl -fsSLO https://www.stunnel.org/downloads/stunnel-5.82-win64-installer.exe \
 && curl -fsSLO https://www.stunnel.org/downloads/stunnel-5.82.tar.gz \
 && printf '%s\n' \
    '722c1ad626919af2b0034666b4d19cc4795e925c32f60e8f3c59af4fb3ad2dfc  stunnel-5.82-win64-installer.exe' \
    '8e7438ccd6b3a2ab05182d0846e112a56a7f557ecdee40de07bf67820008bef7  stunnel-5.82.tar.gz' \
    | sha256sum -c - \
 && sha256sum netstorage-loopback.exe stunnel-5.82-win64-installer.exe stunnel-5.82.tar.gz > SHA256SUMS.txt

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY containers/api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && groupadd -g 10001 netstorage && useradd -u 10001 -g 10001 -M netstorage
COPY containers/api/*.py ./
COPY client-windows/*.ps1 client-windows/*.cmd client-windows/*.bat client-windows/*.txt client-windows/*.tpl /client-windows/
COPY --from=windows /build/*.exe /build/*.tar.gz /build/SHA256SUMS.txt /client-windows/binstaging/
USER 10001:10001
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000","--no-proxy-headers"]
