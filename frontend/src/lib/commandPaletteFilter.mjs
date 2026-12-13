/**
 * Filter and rank command palette items with custom ticker jump fallback.
 * @template {{ id: string; category: string; label: string; hint: string; keywords: string; onSelect: () => void }} T
 * @param {T[]} items
 * @param {string} query
 * @param {(symbol: string) => void} onJumpSymbol
 * @param {() => void} onClose
 * @returns {T[]}
 */
export function filterCommandItems(items, query, onJumpSymbol, onClose) {
  const q = String(query || '').trim().toLowerCase()
  if (!q) return items

  const filtered = items.filter(
    (item) =>
      item.label.toLowerCase().includes(q) ||
      item.category.toLowerCase().includes(q) ||
      item.keywords.toLowerCase().includes(q) ||
      item.hint.toLowerCase().includes(q),
  )

  const upper = String(query || '').trim().toUpperCase()
  if (
    upper &&
    /^[A-Z0-9._^-]{1,20}$/.test(upper) &&
    !filtered.some((item) => item.id === `sym-${upper}`)
  ) {
    const customItem = /** @type {T} */ ({
      id: `sym-custom-${upper}`,
      category: 'Custom Ticker',
      label: `Jump to symbol: ${upper}`,
      hint: 'Load Chart',
      keywords: upper,
      onSelect: () => {
        onJumpSymbol(upper)
        onClose()
      },
    })
    if (filtered.length === 0) {
      filtered.unshift(customItem)
    } else {
      filtered.push(customItem)
    }
  }

  return filtered
}
