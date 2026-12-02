FROM nginx:stable-alpine
RUN rm -f /etc/nginx/conf.d/default.conf
COPY containers/web/nginx.conf /etc/nginx/templates/netstorage.conf.template
COPY containers/web/proxy.inc /etc/nginx/templates/netstorage-proxy.inc.template
COPY containers/web/static /usr/share/nginx/html
