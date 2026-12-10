FROM node:24-bookworm-slim AS frontend
WORKDIR /app
RUN npm install --global pnpm@10.27.0
COPY containers/web/v2/netStorageAdmin/package.json containers/web/v2/netStorageAdmin/pnpm-lock.yaml containers/web/v2/netStorageAdmin/pnpm-workspace.yaml ./
COPY containers/web/v2/netStorageAdmin/patches ./patches
RUN pnpm install --frozen-lockfile
COPY containers/web/v2/netStorageAdmin ./
RUN pnpm build

FROM nginx:stable-alpine
RUN rm -f /etc/nginx/conf.d/default.conf
COPY containers/web/nginx.conf /etc/nginx/templates/netstorage.conf.template
COPY containers/web/proxy.inc /etc/nginx/templates/netstorage-proxy.inc.template
COPY containers/web/admin-tls.inc /etc/nginx/conf.d/netstorage-admin-tls.inc
COPY --from=frontend /app/dist /usr/share/nginx/html
