# NetStorage

Сетевой диск Samba с взаимной TLS-аутентификацией и панелью управления пользователями, сертификатами и правами NT ACL. Панель требует клиентский сертификат администратора, пароль и TOTP. SQLite хранит учётные записи, журнал и проекцию прав. Обновление прав выполняется через Samba в фоновых заданиях.

## Установка на Ubuntu

Автоустановщик рассчитан на Ubuntu 24.04 или 26.04 LTS, x86-64 и минимум 22 ГиБ свободного места для тома размером 10 ГиБ. После установки наружу публикуются HTTPS-панель и TLS-туннель. SMB работает в сети Compose.

Из опубликованного релиза загрузите актуальный `autoinstall.sh` и запустите отдельно:

```bash
curl -fsSL -o autoinstall.sh https://raw.githubusercontent.com/shurma1/netStorage/main/autoinstall.sh
sudo bash ./autoinstall.sh
```

Из локального исходного дерева с Docker и интернетом:

```bash
sudo bash ./autoinstall.sh --local
```

Автоустановщик запрашивает IP, логин, пароль и порты, выделяет ext4-том и показывает путь к ZIP администратора и пароль для `admin.p12`. В Windows импортируйте `ca.crt` в доверенные корневые сертификаты, а `admin.p12` — в личные сертификаты своего пользователя. Войдите в панель, настройте TOTP и сохраните коды восстановления.

## Подключение Windows 10 x64

1. Выпустите ZIP для рабочего пользователя и распакуйте его в закрытую папку.
2. Запустите `setup-windows10.cmd` от имени администратора. Скрипт проверит контрольные суммы, установит KM-TEST и запустит stunnel на `10.255.255.2:445`.
3. В обычном сеансе Windows подключите `Z:` к `\\NETSTORAGE\storage`. Введите логин `NETSTORAGE\имя` и пароль Samba. Для подключения из консоли запустите `connect-z.bat`.

ZIP включает официальный x64 EXE stunnel и исходный архив версии, а также собранный из [loopback.c](client-windows/loopback.c) помощник SetupAPI. Microsoft указывает, что `devcon.exe` из WDK нельзя распространять. [Загрузки stunnel](https://www.stunnel.org/downloads.html), [условия распространения DevCon](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/test-signing).

## Эксплуатация

| Задача | Команда |
| --- | --- |
| Обновить опубликованные образы | `sudo bash ./autoinstall.sh --update` |
| Пересобрать и обновить образы из исходников | `sudo bash ./autoinstall.sh --local --update` |
| Перевыпустить серверный сертификат при смене IP | `sudo bash ./autoinstall.sh --certs-only` |
| Остановить приложение и размонтировать том | `sudo bash ./autoinstall.sh --uninstall` |
| Удалить приложение, том, PKI и базу | `sudo bash ./autoinstall.sh --uninstall --purge` |

Состояние хранится в `/opt/netstorage`, образ тома — в `/var/lib/netstorage/data.img`. Для восстановления второго фактора выполните:

```bash
cd /opt/netstorage
docker compose exec api python manage.py reset-2fa admin
```

Если сертификат администратора отозван или ZIP потерян, введите новый пароль PKCS#12 и сохраните новый ZIP в закрытом каталоге:

```bash
cd /opt/netstorage
umask 077
read -rs -p 'PKCS#12 password: ' p12_password
printf '\n'
printf '%s\n' "$p12_password" |
  docker compose exec -T api python manage.py issue-admin admin > /root/netstorage-admin-recovery.zip
unset p12_password
```

Замените `admin` логином, заданным при установке. После смены IP обновите `connect=` в клиентской конфигурации stunnel и перезапустите службу. Перед увеличением loop-тома остановите приложение и отмонтируйте том. Размер файла увеличивается `fallocate`, затем выполняются `e2fsck -f` и `resize2fs` на размонтированном образе. При расчёте нового размера сохраните системный запас 12 ГиБ.

## Проверки и релиз

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
bash -n autoinstall.sh install/volume.sh
node --check containers/web/static/app.js
```

`tests/smoke.py` рассчитан на отдельную чистую установку с доступом по loopback, портами панели 18443 и TLS 18445 и установленным `smbclient`. Передайте путь к ZIP администратора параметром `--bundle`, логин — параметром `--login`, пароль администратора — через stdin. Тест создаёт рабочие учётные записи, папки и гранты через штатные интерфейсы.

Workflow **Build and release** собирает четыре образа. Ручной запуск с основной ветки публикует образы в GHCR и открывает PR с четырьмя digest-пинами и ревизией установочных файлов. Для первой публикации откройте доступ к пакетам GHCR и разрешите создание PR через GitHub Actions в настройках репозитория.
