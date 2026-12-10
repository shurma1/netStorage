FROM ubuntu:24.04 AS windows
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /build
RUN curl -fsSLO https://www.stunnel.org/downloads/stunnel-5.82-win64-installer.exe \
 && curl -fsSLO https://www.stunnel.org/downloads/stunnel-5.82.tar.gz \
 && curl -fsSLO https://github.com/winfsp/winfsp/releases/download/v2.2/winfsp-2.2.26323.msi \
 && curl -fsSLO https://github.com/rclone/rclone/releases/download/v1.76.0/rclone-v1.76.0-windows-amd64.zip \
 && printf '%s\n' \
    '722c1ad626919af2b0034666b4d19cc4795e925c32f60e8f3c59af4fb3ad2dfc  stunnel-5.82-win64-installer.exe' \
    '8e7438ccd6b3a2ab05182d0846e112a56a7f557ecdee40de07bf67820008bef7  stunnel-5.82.tar.gz' \
    '36ce01f9eedbbe6842b7fb4bedc79d7d4f71983e8aceb6877b46a07b331c7e19  winfsp-2.2.26323.msi' \
    '8b4fd2737ade4e70c057ef4a49deb7cffe94b0fb9d7587c189d149823f21a1dc  rclone-v1.76.0-windows-amd64.zip' \
    > SHA256SUMS.txt \
 && sha256sum -c SHA256SUMS.txt

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY containers/api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && groupadd -g 10001 netstorage && useradd -u 10001 -g 10001 -M netstorage
COPY containers/api/*.py ./
COPY client-windows/rclone/autoinstall.cmd client-windows/rclone/connectR.cmd client-windows/rclone/START-HERE-ru.txt client-windows/stunnel-client.conf.tpl /client-windows/
COPY --from=windows /build/ /client-windows/binstaging/
USER 10001:10001
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000","--no-proxy-headers"]
