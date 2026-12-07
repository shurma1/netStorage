import { Button } from '@/components/ui/button'
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'

export function CertificateReissueDialog({ admin, onConfirm }: { admin: boolean; onConfirm: () => void }) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button type="button">Перевыпустить и скачать</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Перевыпустить сертификат?</DialogTitle>
          <DialogDescription>
            Текущий сертификат будет отозван.
            {admin && ' Чтобы продолжить работу с панелью, подключите новый сертификат из ZIP.'}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button type="button" variant="outline">Отмена</Button>
          </DialogClose>
          <DialogClose asChild>
            <Button type="button" onClick={onConfirm}>Перевыпустить</Button>
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
