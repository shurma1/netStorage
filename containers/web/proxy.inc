proxy_set_header Host $http_host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Ssl-Serial $ssl_client_serial;
proxy_set_header X-NetStorage-Proxy "${WEB_RPC_SECRET}";
proxy_set_header X-Forwarded-For "";
