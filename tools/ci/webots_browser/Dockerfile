ARG WEBOTS_CLOSURE_IMAGE
ARG WEBOTS_BASE_IMAGE
FROM ${WEBOTS_CLOSURE_IMAGE} AS closure
FROM ${WEBOTS_BASE_IMAGE}
ARG WEBOTS_BROWSER_PROFILE
RUN --network=none \
    --mount=from=closure,source=/closure,target=/closure,readonly \
    --mount=source=.,target=/inputs,readonly \
    bash /inputs/install.sh "${WEBOTS_BROWSER_PROFILE}"
