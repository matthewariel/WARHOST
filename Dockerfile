# Settings writer in front of Eugen's official WARNO dedicated server.
# Rebuild this image when eugensystems/warno changes. Do not copy their server arguments.
FROM eugensystems/warno:latest

ARG UPSTREAM_DIGEST=unknown
LABEL org.opencontainers.image.source="https://github.com/matthewariel/WARHOST" \
      org.opencontainers.image.description="WARHOST writes WARNO dedicated-server settings from Unraid form fields, then starts Eugen's official entrypoint." \
      warno.upstream.digest="${UPSTREAM_DIGEST}"

# DepotDownloader (GPL-2.0, https://github.com/SteamRE/DepotDownloader) fetches only
# Config.ini for a bare Workshop id at start. Eugen's image has wget, certificates and time zones today. It had
# python3 once and lost it, so what WARHOST needs is named here.
# Workshop files are never stored in the image.
# Eugen's image is as old as his last patch, so the upgrade brings Debian's fixes for what is in it, such as OpenSSL.
ARG DEPOTDOWNLOADER_VERSION=3.4.0
ARG DEPOTDOWNLOADER_SHA256=a999dec66b4850fc961bd50366696d23c2d0fad7b18790e6a5647b2f19097a53
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3 wget ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && wget -q -O /tmp/depotdownloader.zip "https://github.com/SteamRE/DepotDownloader/releases/download/DepotDownloader_${DEPOTDOWNLOADER_VERSION}/DepotDownloader-linux-x64.zip" \
 && printf '%s  %s\n' "$DEPOTDOWNLOADER_SHA256" /tmp/depotdownloader.zip | sha256sum -c - \
 && python3 -m zipfile -e /tmp/depotdownloader.zip /opt/depotdownloader \
 && chmod 755 /opt/depotdownloader/DepotDownloader \
 && ln -s /opt/depotdownloader/DepotDownloader /usr/local/bin/DepotDownloader \
 && rm /tmp/depotdownloader.zip

# Eugen's image lets everybody replace the program that root runs next. Nothing below /server is anybody else's to change.
RUN useradd --system --user-group --no-create-home --shell /usr/sbin/nologin warhost-web \
 && chmod go-w /server/warno-server

COPY entrypoint-unraid.sh /server/entrypoint-unraid.sh
COPY warhost /server/warhost
COPY webui /server/webui
# The release number, for the log and the page. A build by hand has none.
ARG WARHOST_VERSION=
# Eugen's own sample decks. An owner's settings folder hides the file they come in. Without them a lobby against
# AI needs a deck of the owner's on both sides, so an image of his without that file must not stop the build.
# Then his examples go: Docker copies what is in this folder into a new named volume, and WARHOST would take them for the owner's.
# /run/warhost is there for a container that runs as another user. PID 1 closes it when it is root.
RUN printf '%s\n' "$WARHOST_VERSION" > /server/warhost/version.txt \
 && { cp /server/settings/params_for_ai.json /server/warhost/sample_decks.json || echo 'No sample decks in this image.'; } \
 && rm -f /server/settings/params_for_ai.json /server/settings/variables.ini \
 && install -d -m 1777 /run/warhost \
 && chmod -R go-w,a+rX /server/warhost /server/webui /server/entrypoint-unraid.sh \
 && chmod 755 /server/entrypoint-unraid.sh

WORKDIR /server
ENTRYPOINT ["/server/entrypoint-unraid.sh"]
