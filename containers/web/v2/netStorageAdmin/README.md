# NetStorage Admin

Панель NetStorage на React и TypeScript. Боковое меню ведёт на `/users`, `/files` и `/status`, а `/` открывает «Пользователи». Типизированный API-клиент `/api/v1` подключён к TanStack Query.

## Локальный запуск

Распакуйте `ca.crt` и `client.pem` из ZIP администратора в закрытый каталог вне проекта. В `.env.local` укажите путь к каталогу. Опционально укажите другой адрес NetStorage.

```dotenv
NETSTORAGE_CERT_DIR="/absolute/path/to/netstorage-certificates"
NETSTORAGE_API_ORIGIN="https://45.130.43.27:8443"
```

```bash
pnpm install
pnpm dev
```

Откройте `http://127.0.0.1:5173/` или адрес из вывода Vite. Прокси `/api/v1/` и PEM-файлы используются только в `pnpm dev`.

Если VPN-маршрут не устанавливает TLS-соединение с API, в `.env.local` можно указать `NETSTORAGE_API_INTERFACE="en0"`. Dev-прокси берёт текущий IPv4-адрес интерфейса при каждом новом соединении. При смене IP перезапуск Vite не нужен.

## Production

`pnpm build` собирает статику в `dist/` без переменных и сертификата dev-прокси. В браузере запросы идут по относительным URL `/api/v1/...`. На сервере штатный Nginx раздаёт статику и маршрутизирует API с одного адреса, а браузер предъявляет клиентский сертификат напрямую Nginx.

`pnpm preview` показывает собранную статику без dev-прокси и подходит для проверки интерфейса. Для проверки API production-сборку нужно открыть через Nginx с маршрутом `/api/v1/` на том же адресе.

## Работа с API

Вызовы для чтения и записи объявлены в [`src/api/client.ts`](src/api/client.ts). Настройки `useQuery` и `useMutation` находятся в [`src/api/query.ts`](src/api/query.ts). Компонент `QueryClientProvider` уже подключён.

```tsx
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { netStorageMutations, netStorageQueries } from './api/query.ts'

function useUsers() {
  const client = useQueryClient()
  const users = useQuery(netStorageQueries.users({ page: 1 }))
  const createUser = useMutation(netStorageMutations.createUser(client))
  return { users, createUser }
}
```

Клиент сам получает CSRF-токен из `/auth/me` перед первым изменением. `ApiError` содержит HTTP-статус и, при ошибке валидации, имена полей. `issueCertificate` возвращает `blob`, `filename` и `pkcs12Password`. Если операция вернула `job_id`, используйте `netStorageQueries.job(job_id)` для обновления статуса до `done` или `failed`.

Дерево запрашивает `/fs/tree?include_access=true` один раз для каждого раскрываемого уровня. Тот же массив прав используется в меню папки. При подключении к старой версии API дерево работает без бейджей до обновления API и Samba.

Изменения через локальный прокси применяются к серверу из `NETSTORAGE_API_ORIGIN`. [Описание маршрутов](../../../../docs/admin-api.md) · [TanStack Query](https://tanstack.com/query/latest/docs/framework/react/guides/query-options)
