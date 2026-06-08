FROM --platform=linux/amd64 debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    nasm make ca-certificates dosbox \
    && rm -rf /var/lib/apt/lists/*

COPY --from=mmastrac/openwatcom:2021-06-01 /owc /opt/watcom

ENV WATCOM=/opt/watcom \
    INCLUDE=/opt/watcom/h \
    PATH=/opt/watcom/binl:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

WORKDIR /src
