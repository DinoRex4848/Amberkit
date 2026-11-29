import { useMemo, useRef, type ReactNode } from "react";

/** Python words worth colouring in a VapourSynth script. */
const KEYWORDS = new Set([
  "and", "as", "assert", "break", "class", "continue", "def", "del", "elif", "else", "except", "False", "finally",
  "for", "from", "if", "import", "in", "is", "lambda", "None", "not", "or", "pass", "raise", "return", "True", "try",
  "while", "with", "yield",
]);

// One pass over the text: comments, strings, numbers, words. Anything else is plain.
const TOKEN = /(#[^\n]*)|("""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|[fr]?"(?:\\.|[^"\\\n])*"?|[fr]?'(?:\\.|[^'\\\n])*'?)|(\b\d+(?:\.\d+)?\b)|([A-Za-z_]\w*)/g;

function highlight(code: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  TOKEN.lastIndex = 0;
  while ((m = TOKEN.exec(code))) {
    if (m.index > last) out.push(code.slice(last, m.index));
    const [text, comment, string, number, word] = m;
    const key = m.index;
    if (comment) out.push(<span key={key} className="tok-comment">{text}</span>);
    else if (string) out.push(<span key={key} className="tok-string">{text}</span>);
    else if (number) out.push(<span key={key} className="tok-number">{text}</span>);
    else if (word && KEYWORDS.has(word)) out.push(<span key={key} className="tok-keyword">{text}</span>);
    // core.plugin.Function: the plugin namespace and the call are what a VapourSynth script is made of.
    else if (word && code[m.index - 1] === "." ) out.push(<span key={key} className="tok-call">{text}</span>);
    else if (word === "clip" || word === "core" || word === "vs") out.push(<span key={key} className="tok-name">{text}</span>);
    else out.push(text);
    last = m.index + text.length;
  }
  out.push(code.slice(last));
  return out;
}

/**
 * A small code editor: a text box over a coloured copy of the same text, with line numbers. Tab indents by
 * four spaces (Shift+Tab takes them away). ``errorLine`` marks a line in red.
 */
export function CodeEditor({
  value,
  onChange,
  readOnly,
  errorLine,
  label,
}: {
  value: string;
  onChange: (code: string) => void;
  readOnly?: boolean;
  errorLine?: number;
  label: string;
}) {
  const area = useRef<HTMLTextAreaElement>(null);
  const shown = useRef<HTMLPreElement>(null);
  const gutter = useRef<HTMLDivElement>(null);
  const lines = value.split("\n").length;
  const coloured = useMemo(() => highlight(value), [value]);

  const sync = () => {
    if (!area.current) return;
    shown.current?.scrollTo(area.current.scrollLeft, area.current.scrollTop);
    if (gutter.current) gutter.current.scrollTop = area.current.scrollTop;
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== "Tab" || readOnly) return;
    e.preventDefault();
    e.stopPropagation();
    const el = e.currentTarget;
    const { selectionStart: a, selectionEnd: b } = el;
    const lineStart = value.lastIndexOf("\n", a - 1) + 1;
    if (e.shiftKey) {
      const head = value.slice(lineStart, lineStart + 4);
      const cut = head.length - head.trimStart().length;
      if (!cut) return;
      onChange(value.slice(0, lineStart) + value.slice(lineStart + cut));
      requestAnimationFrame(() => el.setSelectionRange(Math.max(lineStart, a - cut), Math.max(lineStart, b - cut)));
    } else {
      onChange(value.slice(0, a) + "    " + value.slice(b));
      requestAnimationFrame(() => el.setSelectionRange(a + 4, a + 4));
    }
  };

  return (
    <div className={readOnly ? "code-editor read-only" : "code-editor"}>
      <div className="code-gutter" ref={gutter} aria-hidden="true">
        {Array.from({ length: lines }, (_, i) => (
          <div key={i} className={i + 1 === errorLine ? "error" : undefined}>
            {i + 1}
          </div>
        ))}
      </div>
      <div className="code-body">
        <pre className="code-shown" ref={shown} aria-hidden="true">
          {coloured}
          {"\n"}
        </pre>
        <textarea
          ref={area}
          className="code-input"
          value={value}
          spellCheck={false}
          readOnly={readOnly}
          aria-label={label}
          onChange={(e) => onChange(e.target.value)}
          onScroll={sync}
          onKeyDown={onKeyDown}
          wrap="off"
        />
      </div>
    </div>
  );
}
