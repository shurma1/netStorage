import { Button } from '@/components/ui/button'

type UsersPaginationProps = {
  page: number
  hasMore: boolean
  onPageChange: (page: number) => void
}

export function UsersPagination({ page, hasMore, onPageChange }: UsersPaginationProps) {
  return (
    <nav aria-label="Страницы списка пользователей" className="mt-3 flex flex-wrap items-center justify-between gap-2">
      <span className="text-sm text-muted-foreground">Страница {page}</span>
      <div className="flex gap-2">
        <Button type="button" size="sm" variant="outline" disabled={page === 1} onClick={() => onPageChange(page - 1)}>
          Назад
        </Button>
        <Button type="button" size="sm" variant="outline" disabled={!hasMore} onClick={() => onPageChange(page + 1)}>
          Далее
        </Button>
      </div>
    </nav>
  )
}
