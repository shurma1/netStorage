# NetStorage

Samba обслуживает сетевую папку `storage` на TCP 445. Веб-админка открывается по HTTPS и требует клиентский сертификат администратора. FastAPI и агент Samba работают внутри сети Docker. 3x-ui запускается отдельным сервисом в своей сети.

## Установка на Ubuntu

Серверный автоустановщик рассчитан на Ubuntu 24.04 или 26.04 LTS на x86-64. Для тома размером 10 ГиБ нужно не менее 22 ГиБ свободного места. Скрипт настраивает монтирование ext4, собирает образы NetStorage и запускает Compose вместе с 3x-ui.

```bash
git clone https://github.com/shurma1/netStorage.git
cd netStorage
sudo bash ./autoinstall.sh --local
```

При первой установке скрипт запрашивает IP, логин и пароль SMB администратора, размер тома и пути к готовым PEM-файлам. Подготовьте сертификат HTTPS-сервера и его незашифрованный закрытый ключ, CA клиентского сертификата и открытый клиентский сертификат администратора. Эти файлы можно указать параметрами `--server-cert`, `--server-key`, `--admin-ca` и `--admin-cert`. Закрытый ключ клиента нужен только браузеру администратора.

Для установки готовых образов используйте версию `autoinstall.sh` из релиза с заполненными `RELEASE_REF` и `IMAGE_*` без параметра `--local`. Ручной запуск workflow **Build and release** публикует три образа проекта и открывает черновик PR с их digest-пинами.

## Ручное развёртывание

Используйте Linux с Docker Engine, Docker Compose и поддержкой nftables. Для данных Samba нужна файловая система с поддержкой ACL и расширенных атрибутов `security.*`, например ext4.

Создайте `.env` рядом с `docker-compose.yml` и заполните параметры. Для трёх секретов используйте разные значения, например вывод `openssl rand -hex 32` для каждого.

```dotenv
SERVER_IP=192.0.2.10
BIND_IP=0.0.0.0
ADMIN_PANEL_PORT=8443
# SMB_BIND_IP=192.0.2.10
STATE_DIR=/opt/netstorage
DATA_DIR=/mnt/netstorage-data
VOLUME_ID=<идентификатор-тома>
SVC_SMB_PASSWORD=<пароль-внутренней-учётной-записи-Samba>
INTERNAL_RPC_SECRET=<секрет-агента-Samba>
WEB_RPC_SECRET=<секрет-веб-прокси>
```

Укажите IP, по которому пользователи открывают админку, в `SERVER_IP`. `BIND_IP` задаёт адрес публикации HTTPS и SMB по умолчанию. `SMB_BIND_IP` позволяет выбрать для SMB другой интерфейс. Для публикации Samba по IPv6 задайте IPv6-адрес в `SMB_BIND_IP` и включите IPv6 в сети Compose через `NETSTORAGE_ENABLE_IPV6=true`.

Подмонтируйте том данных, создайте на нём каталог `storage` и поместите значение `VOLUME_ID` в файл `.volume-id` в корне тома. Подготовьте каталог базы данных.

```bash
sudo install -d -m 0750 /mnt/netstorage-data/storage
sudo install -d -o 10001 -g 10001 -m 0700 /opt/netstorage/db
chmod 600 .env
```

Поместите готовый сертификат HTTPS-сервера в `$STATE_DIR/pki/server/server.crt`, его закрытый ключ в `$STATE_DIR/pki/server/server.pem` и CA клиентского сертификата администратора в `$STATE_DIR/pki/ca/ca.crt`. При необходимости задайте отдельные пути через `SERVER_CERT_FILE`, `SERVER_KEY_FILE` и `ADMIN_CA_FILE`. Сертификат сервера должен соответствовать адресу панели. Доверенный CA сервера и клиентский сертификат с ключом загрузите в браузер администратора.

```bash
docker compose build samba api web
docker compose up -d --wait
docker compose exec api python manage.py bootstrap nsadmin
docker compose exec -T api python manage.py set-admin-certificate nsadmin < /path/to/admin.crt
```

`bootstrap` запросит пароль SMB для администратора. `set-admin-certificate` принимает открытый клиентский сертификат администратора в PEM. Этой же командой можно заменить привязку при ротации. Пользователь открывает веб-панель по адресу `https://<SERVER_IP>:8443`.

## Обновление действующей установки

Перед обновлением сохраните резервную копию тома данных. Для установки со службой `netstorage-volume` и маркером `/opt/netstorage/.installed` перейдите в каталог клона на сервере.

```bash
git pull --ff-only origin main
sudo bash ./autoinstall.sh --local --update
sudo docker compose --project-directory /opt/netstorage ps
```

Скрипт собирает новые образы до переключения контейнеров, проверяет пути к действующим каталогам данных и сохраняет конфигурацию и SQLite в `/opt/netstorage/backups/update-*`. Если новая версия не запускается, скрипт возвращает предыдущую конфигурацию и базу. Действующий сертификат администратора привязывается к новой схеме при запуске API. После перехода с прежней версии зайдите в панель и заполните список адресов для TCP 445.

Для установки, развёрнутой вручную без серверного автоустановщика, используйте прежние `STATE_DIR`, `DATA_DIR`, `VOLUME_ID` и секреты. Измените `IMAGE_SAMBA`, `IMAGE_API` и `IMAGE_WEB` на образы новой версии или уберите эти параметры из `.env` для локальной сборки. Обновите контейнеры с тем же именем проекта Compose.

```bash
docker compose build samba api web
docker compose up -d --wait --remove-orphans
```

## Доступ к Samba

В боковом меню откройте **Настройки**. Панель показывает IP текущего HTTPS-клиента и значение `SERVER_IP`. Введите отдельные IPv4 или IPv6 через запятую и нажмите **Применить**. Применённый список хранится в `$STATE_DIR/samba-state/users/smb-allowlist.json` и загружается до запуска Samba. При пустом списке внешние подключения к TCP 445 закрыты. Если SMB и веб-трафик идут разными маршрутами, укажите в списке адрес источника именно SMB-соединения, который видит сервер.

Клиенты подключаются напрямую с учётными данными Samba. Например, в Windows откройте `\\192.0.2.10\storage`. Из Linux можно проверить командой `smbclient //192.0.2.10/storage -U 'NETSTORAGE/maria'`. Доступ к файлам определяется правами в админке.

## 3x-ui

Compose по умолчанию использует 3x-ui `v2.9.4` с Xray `26.4.25`.

Откройте `https://<SERVER_IP>:2053/` и предъявите тот же клиентский сертификат, что и при входе в админку NetStorage. Nginx использует общую проверку привязки сертификата к администратору и обслуживает HTTPS тем же серверным сертификатом. После проверки 3x-ui открывает собственную форму входа. Прямой HTTP-порт контейнера остаётся внутри Docker.

По умолчанию HTTPS-панель 3x-ui публикуется на `BIND_IP`. Параметры `XUI_BIND_IP` и `XUI_PANEL_PORT` в `.env` позволяют задать отдельный адрес и порт. Чтобы применить их, выполните `docker compose up -d --no-build web` с конфигурацией действующей установки.

Данные 3x-ui сохраняются в именованных томах Compose. TCP 2053 предназначен для панели, TCP 443 — для VLESS, а TCP 445 — для Samba. [Инструкция 3x-ui](https://github.com/MHSanaei/3x-ui/wiki/Installation)

### VLESS на TCP 443

Compose публикует TCP 443 напрямую в контейнер 3x-ui на `BIND_IP`. Для VLESS задайте в 3x-ui `Listen IP = 0.0.0.0` и `Port = 443`. В клиенте используйте внешний IP сервера и порт 443. При переходе с порта 10443 измените порт в существующем входе и заново импортируйте клиентскую ссылку.

Для VLESS + REALITY на Xray 26.4.25 проверены `Target = www.apple.com:443` и `Server Names = www.apple.com`. В SNI клиента укажите `www.apple.com`. У `www.microsoft.com` встречается TLS-запись сертификата размером 8273 байта, из-за которой эта версия REALITY может оборвать рукопожатие. [Разбор ошибки Xray](https://github.com/XTLS/Xray-core/issues/6356)

Выберите транспорт TCP (Raw), установите `Security: none` и сгенерируйте ключи в разделе **VLESS Encryption**. Панель сохранит пару `decryption` и `encryption` и включит клиентское значение в ссылку подключения. Для этого режима сертификат и SNI не нужны. Импортируйте ссылку в клиент с поддержкой VLESS Encryption. [Настройка VLESS в Xray](https://xtls.github.io/en/config/inbounds/vless.html)

Для доступа к внутренним корпоративным сервисам серверу нужен маршрут до их адресов. Если прямой outbound Xray блокирует эти адреса, добавьте разрешающие `finalRules` для нужных подсетей и портов. [Правила прямого outbound Xray](https://xtls.github.io/en/config/outbounds/freedom.html#finalrules-finalruleobject)

## Проверки

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
bash -n autoinstall.sh
bash -n install/volume.sh
(cd containers/web/v2/netStorageAdmin && pnpm install --frozen-lockfile && pnpm lint && pnpm build)
```

`tests/smoke.py` рассчитан на отдельную чистую установку. Он проверяет mTLS обеих панелей, CSRF, фильтр TCP 445 и ACL. Нужен `smbclient` на машине, с которой запускается тест. Передайте сертификат CA сервера, клиентские PEM-файлы администратора и его пароль SMB через stdin. Параметр `--smb-client-ip` позволяет явно указать источник SMB, если он отличается от IP HTTPS-клиента.

API описан в [документации админки](docs/admin-api.md).
