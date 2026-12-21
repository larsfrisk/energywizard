# EnergyWizard Lokal: appens kod ovanpå grunden (Dockerfile.bas). Byggs av lokal.yml från repots rot.
ARG BAS
FROM ${BAS}
ARG ENERGYWIZARD_COMMIT=
COPY LICENSE /LICENSE
COPY ha-addon/smartbox/rootfs/run.sh /run.sh
COPY ewapp /ewapp
COPY webdashboard /webdashboard
COPY smartbox /smartbox
RUN chmod +x /run.sh && cp /LICENSE /smartbox/LICENSE && printf '%.8s\n' "${ENERGYWIZARD_COMMIT}" > /smartbox/VERSION \
    && cd /ewapp && python make_icons.py
ENV APP_VERSION=${ENERGYWIZARD_COMMIT}
LABEL org.opencontainers.image.revision=${ENERGYWIZARD_COMMIT} org.opencontainers.image.licenses=AGPL-3.0 \
      org.opencontainers.image.source=https://github.com/larsfrisk/energywizard
WORKDIR /smartbox
EXPOSE 8502 8503
VOLUME /data
CMD ["/run.sh"]
