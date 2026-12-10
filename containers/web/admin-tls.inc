server_name _;
ssl_protocols TLSv1.3;
ssl_certificate /pki/server/server.crt;
ssl_certificate_key /pki/server/server.pem;
ssl_client_certificate /pki/ca/ca.crt;
ssl_verify_client on;
ssl_session_tickets off;
ssl_session_cache off;
server_tokens off;

add_header Strict-Transport-Security "max-age=31536000" always;

resolver 127.0.0.11 valid=10s ipv6=off;
set $backend api:8000;

location = /internal/cert-check {
    internal;
    proxy_pass http://$backend/internal/cert-check;
    proxy_method GET;
    proxy_pass_request_body off;
    proxy_set_header Content-Length "";
    include /etc/nginx/conf.d/netstorage-proxy.inc;
}

location ^~ /internal/ { return 404; }
