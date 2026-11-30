import type { MouseEvent } from 'react'

/** معالجات الضغط الموحّدة: فأرة على mousedown (بلا سحب التركيز)، ولوحة مفاتيح على click. */
export function pressHandlers(onRun: () => void, disabled?: boolean) {
  return {
    onMouseDown: (e: MouseEvent) => {
      e.preventDefault()
      if (!disabled && e.button === 0) onRun()
    },
    onClick: (e: MouseEvent) => {
      if (e.detail === 0 && !disabled) onRun()
    },
  }
}
