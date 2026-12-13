export interface FilterableCommandItem {
  id: string
  category: string
  label: string
  hint: string
  keywords: string
  onSelect: () => void
}

export function filterCommandItems<T extends FilterableCommandItem>(
  items: T[],
  query: string,
  onJumpSymbol: (symbol: string) => void,
  onClose: () => void,
): T[]
