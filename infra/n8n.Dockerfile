FROM python:3.12.11-slim AS exports
WORKDIR /source
COPY workflows/n8n/ workflows/
COPY tests/probe.json infra/import.py ./
ARG PROJECT
RUN python import.py

FROM n8nio/n8n@sha256:9a233a6b05e1265c17b6969e4e8514529981cb2b9711c8b8e3d5be2b6b44eb03
COPY --from=exports /source/bundle/ /bundle/
ENTRYPOINT ["tini", "--", "/bin/sh", "-ec"]
CMD ["n8n import:workflow --input=/bundle/all.json && for id in $(cat /bundle/ids); do n8n publish:workflow --id=$id || exit 1; done && exec n8n start"]
