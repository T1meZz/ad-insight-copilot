import ReactMarkdown, { type Components } from "react-markdown";
import type { ReactNode } from "react";
import { untranslated } from "../../i18n/core";
import remarkGfm from "remark-gfm";

// module constant: new component functions on every render would remount the whole document
const COMPONENTS: Components = {
  h1: ({ children }) => <h1 className="mb-3 text-lg font-semibold text-slate-900">{children}</h1>,
  h2: ({ children }) => <h2 className="mb-2 mt-5 text-sm font-semibold uppercase tracking-wide text-slate-500">{children}</h2>,
  h3: ({ children }) => <h3 className="mb-1.5 mt-4 font-semibold text-slate-900">{children}</h3>,
  p: ({ children }) => <p className="mb-3">{children}</p>,
  ul: ({ children }) => <ul className="mb-3 list-disc space-y-1 pl-5">{children}</ul>,
  ol: ({ children }) => <ol className="mb-3 list-decimal space-y-1 pl-5">{children}</ol>,
  blockquote: ({ children }) => <blockquote className="mb-3 rounded-md bg-amber-50 px-3 py-2 text-amber-900 ring-1 ring-inset ring-amber-200">{children}</blockquote>,
  code: ({ children }) => <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[12px] text-slate-800">{children}</code>,
  li: ({ children }) => <li>{children}</li>,
  strong: ({ children }) => <strong className="font-semibold text-slate-900">{children}</strong>,
  table: ({ children }) => <div className="mb-3 overflow-x-auto"><table className="min-w-full text-xs">{children}</table></div>,
  // keep remark-gfm's column alignment (style.textAlign) so numeric columns stay right-aligned
  th: ({ children, style }) => <th style={{ textAlign: "left", ...style }} className="border-b border-slate-200 px-2 py-1 font-medium text-slate-500">{children}</th>,
  td: ({ children, style }) => <td style={style} className="tabular border-b border-slate-100 px-2 py-1">{children}</td>,
  a: ({ children, href }) => <a href={href} className="text-brand-600 underline" target="_blank" rel="noreferrer">{children}</a>,
};

type Render = (p: object) => ReactNode;
const ORIGINAL = Object.fromEntries(Object.entries(COMPONENTS).map(([k, f]) => [k, (p: object) => untranslated(() => (f as Render)(p))])) as Components;

/** `original` shows the text exactly as written, also in the Chinese interface.
 *  Markdown with app typography. Raw HTML in documents is not rendered. */
export function Markdown({ children, original }: { children: string; original?: boolean }) {
  return (
    <div className="text-sm leading-relaxed text-slate-700">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={original ? ORIGINAL : COMPONENTS}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
