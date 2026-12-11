FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS build
WORKDIR /build
RUN apt-get update && apt-get download tinydns=1:1.05-22 axfrdns=1:1.05-22 ucspi-tcp=1:0.88-13 && \
    for package in *.deb; do dpkg-deb -x "$package" /runtime; done
COPY data /zone/data
WORKDIR /zone
RUN /runtime/usr/sbin/tinydns-data

FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
LABEL org.opencontainers.image.source="https://github.com/y1wtt/takamagahara"
COPY --from=build /runtime/usr/sbin/tinydns /runtime/usr/sbin/axfrdns /runtime/usr/bin/tcpserver /usr/local/bin/
COPY --from=build /runtime/usr/share/doc/tinydns/copyright /usr/share/doc/tinydns/copyright
COPY --from=build /runtime/usr/share/doc/ucspi-tcp/copyright /usr/share/doc/ucspi-tcp/copyright
COPY --from=build /zone/data.cdb /zone/data.cdb
ENV ROOT=/zone IP=0.0.0.0 UID=65534 GID=65534 AXFR=""
CMD ["tinydns"]
