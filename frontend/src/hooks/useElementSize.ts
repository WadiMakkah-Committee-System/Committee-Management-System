import { useEffect, useRef, useState } from 'react'

/**
 * الهدف:
 * معرفة حجم عنصر في الصفحة وتحديثه كلما تغيّرت مساحته (فتح أو طي اللوحات،
 * تكبير النافذة، تدوير الجوال).
 *
 * المخرجات:
 * - ref: يُربط بالعنصر المراد قياسه.
 * - size: العرض والارتفاع الحاليين بالبكسل. القيمة ما تتغير إلا إذا تغيّر
 *   الحجم المقرّب لأقرب بكسل، عشان ما يعاد الرسم بدون داعٍ.
 *
 * التأثيرات الجانبية: ResizeObserver واحد للعنصر، يُفصل عند إزالة المكوّن.
 *
 * ملاحظة: نُقل كما هو من PresentationStage.tsx (2026-12-13) ليستخدمه عارض
 * الملفات العام أيضًا.
 */
export function useElementSize<T extends HTMLElement>() {
  const ref = useRef<T | null>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      setSize((prev) =>
        Math.round(prev.width) === Math.round(width) && Math.round(prev.height) === Math.round(height)
          ? prev
          : { width, height },
      )
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return { ref, size }
}
