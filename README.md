# NetStorage

Samba обслуживает сетевую папку `storage` на TCP 445. Веб-админка открывается по HTTPS и требует клиентский сертификат администратора. FastAPI и агент Samba работают внутри сети Docker. wg-easy обслуживает VPN AmneziaWG в отдельной сети Docker.

## Установка на Ubuntu

Серверный автоустановщик рассчитан на Ubuntu 24.04 или 26.04 LTS на x86-64. Для тома размером 10 ГиБ нужно не менее 22 ГиБ свободного места. Скрипт настраивает монтирование ext4, собирает образы NetStorage и запускает Compose вместе с wg-easy.

```bash
git clone https://github.com/shurma1/netStorage.git
cd netStorage
sudo bash ./autoinstall.sh --local
```

При первой установке скрипт запрашивает IP, логин и пароль SMB администратора, размер тома и пути к готовым PEM-файлам. Подготовьте сертификат HTTPS-сервера и его незашифрованный закрытый ключ, CA клиентского сертификата и открытый клиентский сертификат администратора. Эти файлы можно указать параметрами `--server-cert`, `--server-key`, `--admin-ca` и `--admin-cert`. Закрытый ключ клиента нужен только браузеру администратора.

Для установки готовых образов используйте версию `autoinstall.sh` из релиза с заполненными `RELEASE_REF` и `IMAGE_*` без параметра `--local`. Ручной запуск workflow **Build and release** публикует три образа проекта и открывает черновик PR с их digest-пинами.

## Ручное развёртывание

Используйте Linux с Docker Engine, Docker Compose, поддержкой nftables и устройством `/dev/net/tun`. Для данных Samba нужна файловая система с поддержкой ACL и расширенных атрибутов `security.*`, например ext4.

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

Укажите IP, по которому пользователи открывают админку, в `SERVER_IP`. `BIND_IP` задаёт адрес публикации HTTPS, SMB и VPN по умолчанию. `SMB_BIND_IP` позволяет выбрать для SMB другой интерфейс. Для публикации Samba по IPv6 задайте IPv6-адрес в `SMB_BIND_IP` и включите IPv6 в сети Compose через `NETSTORAGE_ENABLE_IPV6=true`.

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

При переходе с 3x-ui автообновлятор удаляет старый контейнер и запускает wg-easy с новым томом. Он переносит значения `XUI_BIND_IP` и `XUI_PANEL_PORT` в `WG_EASY_BIND_IP` и `WG_EASY_PANEL_PORT`, если новые параметры ещё не заданы. После обновления пройдите первоначальную настройку wg-easy и создайте конфигурации клиентов AmneziaWG.

Для установки, развёрнутой вручную без серверного автоустановщика, используйте прежние `STATE_DIR`, `DATA_DIR`, `VOLUME_ID` и секреты. Измените `IMAGE_SAMBA`, `IMAGE_API` и `IMAGE_WEB` на образы новой версии или уберите эти параметры из `.env` для локальной сборки. Если вы задавали отдельный адрес или порт VPN-панели, переименуйте параметры по указанной выше схеме. Обновите контейнеры с тем же именем проекта Compose.

```bash
docker compose build samba api web
docker compose pull wg-easy
docker compose up -d --wait --remove-orphans
```

## Доступ к Samba

В боковом меню откройте **Настройки**. Панель показывает IP текущего HTTPS-клиента и значение `SERVER_IP`. Введите отдельные IPv4 или IPv6 через запятую и нажмите **Применить**. Применённый список хранится в `$STATE_DIR/samba-state/users/smb-allowlist.json` и загружается до запуска Samba. При пустом списке внешние подключения к TCP 445 закрыты. Если SMB и веб-трафик идут разными маршрутами, укажите в списке адрес источника именно SMB-соединения, который видит сервер.

Клиенты подключаются напрямую с учётными данными Samba. Для папки `storage` обязательно шифрование SMB3. Например, в Windows откройте `\\192.0.2.10\storage`. Из Linux можно проверить командой `smbclient //192.0.2.10/storage -U 'NETSTORAGE/maria'`. Доступ к файлам определяется правами в админке.

## wg-easy и AmneziaWG

Compose использует официальный wg-easy 15.5.0 с поддержкой AmneziaWG 3.1. Контейнеру доступно устройство `/dev/net/tun` для работы без отдельного модуля AmneziaWG на хосте. Настройки и ключи wg-easy сохраняются в именованном томе `wireguard`. [Релиз wg-easy 15.5.0](https://github.com/wg-easy/wg-easy/releases/tag/v15.5.0)

Откройте `https://<SERVER_IP>:2053/` с тем же клиентским сертификатом, что и для основной админки NetStorage. При первом входе создайте учётную запись wg-easy и укажите внешний IPv4-адрес или DNS-имя VPN-сервера и порт 51820. Создайте клиента и импортируйте конфигурацию в приложение с поддержкой AmneziaWG 3.1. [Настройка wg-easy](https://wg-easy.github.io/wg-easy/v15.5/guides/setup/)

VPN принимает подключения по UDP 51820 на `BIND_IP`. Если сервер находится за NAT или внешним межсетевым экраном, обеспечьте доступ к UDP 51820. HTTPS-панель можно опубликовать на отдельном адресе и порту через `WG_EASY_BIND_IP` и `WG_EASY_PANEL_PORT` в `.env`. Чтобы применить эти два параметра, выполните `docker compose up -d --no-build web` с конфигурацией действующей установки. Nginx подключается к wg-easy через Unix-сокет, доступ к панели по сети проходит через mTLS.

## Проверки

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
bash -n autoinstall.sh
bash -n install/volume.sh
(cd containers/web/v2/netStorageAdmin && pnpm install --frozen-lockfile && pnpm lint && pnpm build)
```

`tests/smoke.py` рассчитан на отдельную чистую установку. Он проверяет mTLS обеих панелей, наличие интерфейса AmneziaWG, CSRF, фильтр TCP 445 и ACL. Нужен `smbclient` на машине, с которой запускается тест. Передайте сертификат CA сервера, клиентские PEM-файлы администратора и его пароль SMB через stdin. Параметр `--vpn` задаёт HTTPS-порт wg-easy. Параметр `--smb-client-ip` позволяет явно указать источник SMB, если он отличается от IP HTTPS-клиента.

API описан в [документации админки](docs/admin-api.md).
