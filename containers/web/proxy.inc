proxy_set_header Host $http_host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Admin-Certificate $ssl_client_escaped_cert;
proxy_set_header X-NetStorage-Proxy "${WEB_RPC_SECRET}";
proxy_set_header X-Forwarded-For "";
