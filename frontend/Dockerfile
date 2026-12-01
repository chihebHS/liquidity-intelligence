# Web interface (Next.js standalone server). It renders on the server and calls the API
# (the Python image, port 8030) at LIQUIDITY_API_URL; the browser only talks to this server.
#   docker build -t liquidity-web frontend
#   docker run -p 3000:3000 -e LIQUIDITY_API_URL=http://host.docker.internal:8030 liquidity-web
FROM node:24.11-alpine3.22 AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN npx next build

FROM node:24.11-alpine3.22
# Security updates for the base system; npm, corepack and yarn are build tools the
# standalone server never uses, so they leave the runtime image (and its attack surface).
RUN apk upgrade --no-cache \
    && rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack /opt/yarn-* \
       /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack /usr/local/bin/yarn /usr/local/bin/yarnpkg
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000
COPY --from=build --chown=10001:10001 /app/.next/standalone ./
COPY --from=build --chown=10001:10001 /app/.next/static ./.next/static
USER 10001
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD wget -qO- http://127.0.0.1:3000/healthz >/dev/null || exit 1
CMD ["node", "server.js"]
