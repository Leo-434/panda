/**
 * Markdown renderer for AI text bubbles.
 *
 * Wraps ``react-markdown`` with:
 *   * remark-gfm   — tables, task lists, strikethrough, autolinks
 *   * rehype-highlight — code-block syntax highlighting (uses
 *     lowlight bundled by the plugin; we style ``.hljs-*`` classes
 *     in ``index.css``)
 *
 * Custom ``<code>`` renderer gives every fenced block a "Copy"
 * button. Inline code is left to default styling.
 *
 * Streaming-safety: a half-open ``\`\`\`lang`` fence at the cut
 * point would otherwise make remark-markdown consume the rest of
 * the document as code. We pre-process the input to balance
 * fences before parsing.
 */

import { memo } from "react";
import { Check, Copy } from "lucide-react";
import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";

import { useClipboard } from "@/hooks/useClipboard";
import { cn } from "@/lib/utils";

interface MarkdownProps {
  text: string;
  className?: string;
}

export const Markdown = memo(function Markdown({
  text,
  className,
}: MarkdownProps) {
  const balanced = balanceFences(text);
  return (
    <div className={cn("prose-chat", className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: true, ignoreMissing: true }]]}
        components={{
          // Block-level code (rehype-highlight already added the
          // ``hljs language-xxx`` classes). We render a wrapper with
          // a copy button.
          pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
          // Inline code default — small monospace.
          code: ({ className, children, ...rest }) => (
            <code className={cn("rounded bg-muted px-1 py-0.5 text-sm", className)} {...rest}>
              {children}
            </code>
          ),
          a: ({ children, href, ...rest }) => (
            <a
              href={href}
              target="_blank"
              rel="noreferrer noopener"
              className="text-primary underline underline-offset-2"
              {...rest}
            >
              {children}
            </a>
          ),
        }}
      >
        {balanced}
      </ReactMarkdown>
    </div>
  );
});


function CodeBlock({ children }: { children: React.ReactNode }) {
  const { copy, copied } = useClipboard();
  // Extract the raw text — react-markdown gives us the <code>
  // child; we read its ``children`` recursively.
  const raw = extractText(children);

  return (
    <div className="group relative my-2 overflow-hidden rounded-md border border-border bg-[#0d1117]">
      <button
        type="button"
        onClick={() => void copy(raw)}
        className="absolute right-2 top-2 z-10 inline-flex items-center gap-1 rounded border border-border/40 bg-background/60 px-2 py-1 text-xs text-muted-foreground opacity-0 transition group-hover:opacity-100 hover:text-foreground"
        aria-label="Copy code"
      >
        {copied ? <Check className="size-3" /> : <Copy className="size-3" />}
        {copied ? "copied" : "copy"}
      </button>
      <pre className="overflow-x-auto p-3 text-sm leading-relaxed text-[#c9d1d9]">
        {children}
      </pre>
    </div>
  );
}


function extractText(node: React.ReactNode): string {
  if (typeof node === "string") return node;
  if (typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(extractText).join("");
  if (node && typeof node === "object" && "props" in node) {
    // @ts-expect-error props is a generic record at runtime
    return extractText(node.props.children);
  }
  return "";
}


/**
 * Close any unbalanced ``\`\`\`...`` fence so streaming doesn't
 * trigger "everything-is-code" rendering between events.
 */
function balanceFences(text: string): string {
  const fences = (text.match(/```/g) ?? []).length;
  if (fences % 2 === 1) {
    return text + "\n```";
  }
  return text;
}
