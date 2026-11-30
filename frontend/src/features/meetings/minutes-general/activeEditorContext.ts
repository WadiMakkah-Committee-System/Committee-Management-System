import { createContext, useContext } from 'react'
import type { Editor } from '@tiptap/react'

/**
 * الهدف:
 * ربط شريط أدوات المحضر الثابت (MinutesToolbar) بالمحرر الغني الذي يكتب فيه
 * المستخدم الآن — مثل الوورد: شريط واحد أعلى المستند يطبَّق على مكان المؤشر.
 *
 * المسؤولية:
 * يحفظ "آخر محرر غني نشط" بالمستند. كل RichTextEditor يسجّل نفسه عند التركيز،
 * وأي خانة نصية عادية (InlineText) تلغي التسجيل عند التركيز عليها حتى لا يطبَّق
 * التنسيق على قسم آخر غير الظاهر للمستخدم.
 *
 * ملاحظات:
 * - لا نلغي التسجيل عند فقد التركيز (blur): الضغط على زر بالشريط عبر لوحة
 *   المفاتيح يُفقد المحرر تركيزه، والأمر يعيد التركيز لنفس موضع المؤشر
 *   (chain().focus()) — نفس سلوك الوورد.
 * - المزوّد اختياري: بدونه (مثل وضع العرض أو الاختبارات) تعمل المحررات بلا شريط.
 * - لا يمس البيانات ولا الخادم إطلاقًا — حالة واجهة فقط.
 */

export interface ActiveEditorContextValue {
  /** المحرر النشط الآن (أو null لو لا يوجد قسم غني محدد). */
  editor: Editor | null
  /** يسجّل محررًا كنشط (يُستدعى عند التركيز). */
  activate: (editor: Editor) => void
  /** يلغي التسجيل — لو مُرِّر محرر، يُلغى فقط إذا كان هو النشط (مثل عند إزالته من الصفحة). */
  release: (editor?: Editor) => void
}

export const ActiveEditorContext = createContext<ActiveEditorContextValue | null>(null)

/**
 * الهدف: الوصول لحالة المحرر النشط من الشريط أو من المحررات.
 *
 * المخرجات: قيمة السياق، أو null لو لا يوجد مزوّد (فيعمل المكوّن بدون شريط).
 */
export function useActiveEditor(): ActiveEditorContextValue | null {
  return useContext(ActiveEditorContext)
}
