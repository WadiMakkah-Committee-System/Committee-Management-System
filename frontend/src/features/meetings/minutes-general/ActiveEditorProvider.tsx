import { useCallback, useMemo, useState, type ReactNode } from 'react'
import type { Editor } from '@tiptap/react'
import { ActiveEditorContext } from './activeEditorContext'

/**
 * الهدف: توفير "المحرر النشط" لمستند محضر واحد وشريط أدواته.
 *
 * المدخلات:
 * - children: الشريط والمستند (يجب أن يكونا داخل نفس المزوّد).
 *
 * التأثيرات الجانبية: حالة React محلية فقط.
 */
export function ActiveEditorProvider({ children }: { children: ReactNode }) {
  const [editor, setEditor] = useState<Editor | null>(null)

  const activate = useCallback((next: Editor) => setEditor(next), [])
  const release = useCallback(
    (target?: Editor) => setEditor((current) => (target && current !== target ? current : null)),
    [],
  )

  const value = useMemo(() => ({ editor, activate, release }), [editor, activate, release])
  return <ActiveEditorContext.Provider value={value}>{children}</ActiveEditorContext.Provider>
}
