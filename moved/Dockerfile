# One-time image for ghcr.io/suchamoneypit/warhost:latest, the name WARHOST had
# before the GitHub account became matthewariel. It is the current WARHOST image
# with a start script that tells the operator to change Repository.
# Build and push by hand once; the rebuild workflow does not publish it.
FROM ghcr.io/matthewariel/warhost:latest

COPY moved/moved.sh /server/moved.sh
RUN chmod 755 /server/moved.sh

LABEL org.opencontainers.image.description="WARHOST moved to ghcr.io/matthewariel/warhost:latest. This name gets no more updates." \
      warhost.moved.to="ghcr.io/matthewariel/warhost:latest"

ENTRYPOINT ["/server/moved.sh"]
