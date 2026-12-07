const sizeFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 })
const sizeUnits = ['Б', 'КиБ', 'МБ', 'ГБ', 'ТиБ']

export function formatSize(bytes: number) {
  let size = bytes
  let unit = 0
  while (size >= 1024 && unit < sizeUnits.length - 1) {
    size /= 1024
    unit++
  }
  return `${sizeFormat.format(size)} ${sizeUnits[unit]}`
}
