import type { ReactNode } from "react";

/**
 * A small Markdown renderer for the agents' output: headings, paragraphs, bullet and
 * numbered lists, tables, bold, italic and inline code. It builds React elements (never
 * raw HTML), so text written by a language model cannot inject markup. The agents only
 * produce this subset, which keeps a full Markdown library out of the bundle.
 */

export interface Heading {
    id: string;
    text: string;
}

type Block =
    | { kind: "heading"; level: 2 | 3; text: string; id: string }
    | { kind: "paragraph"; text: string }
    | { kind: "list"; ordered: boolean; items: string[] }
    | { kind: "table"; header: string[]; rows: string[][] };

export function slug(text: string): string {
    return (
        text
            .toLowerCase()
            .normalize("NFD")
            .replace(/[̀-ͯ]/g, "")
            .replace(/[^a-z0-9]+/g, "-")
            .replace(/^-|-$/g, "") || "section"
    );
}

function cells(line: string): string[] {
    return line
        .trim()
        .replace(/^\|/, "")
        .replace(/\|$/, "")
        .split("|")
        .map((c) => c.trim());
}

function parse(markdown: string): Block[] {
    const lines = markdown.replace(/\r\n/g, "\n").split("\n");
    const blocks: Block[] = [];
    let i = 0;
    while (i < lines.length) {
        const line = (lines[i] ?? "").trimEnd();
        const trimmed = line.trim();
        if (!trimmed) {
            i++;
            continue;
        }
        const heading = /^(#{1,4})\s+(.*)$/.exec(trimmed);
        if (heading) {
            const text = (heading[2] ?? "").trim();
            const level = (heading[1] ?? "").length <= 2 ? 2 : 3;
            blocks.push({ kind: "heading", level, text, id: slug(text) });
            i++;
            continue;
        }
        if (trimmed.startsWith("|") && /^\|?\s*:?-{2,}/.test((lines[i + 1] ?? "").trim())) {
            const header = cells(trimmed);
            const rows: string[][] = [];
            i += 2;
            while (i < lines.length && (lines[i] ?? "").trim().startsWith("|")) {
                rows.push(cells(lines[i] ?? ""));
                i++;
            }
            blocks.push({ kind: "table", header, rows });
            continue;
        }
        const bullet = /^[-*•]\s+/;
        const numbered = /^\d+[.)]\s+/;
        if (bullet.test(trimmed) || numbered.test(trimmed)) {
            const ordered = numbered.test(trimmed);
            const pattern = ordered ? numbered : bullet;
            const items: string[] = [];
            while (i < lines.length && pattern.test((lines[i] ?? "").trim())) {
                items.push((lines[i] ?? "").trim().replace(pattern, ""));
                i++;
            }
            blocks.push({ kind: "list", ordered, items });
            continue;
        }
        const para: string[] = [];
        while (i < lines.length) {
            const t = (lines[i] ?? "").trim();
            if (!t || /^#{1,4}\s/.test(t) || bullet.test(t) || numbered.test(t) || t.startsWith("|")) break;
            para.push(t);
            i++;
        }
        blocks.push({ kind: "paragraph", text: para.join(" ") });
    }
    return blocks;
}

/** Headings of level 2, in order, for a table of contents. */
export function headings(markdown: string): Heading[] {
    return parse(markdown).flatMap((b) =>
        b.kind === "heading" && b.level === 2 ? [{ id: b.id, text: b.text }] : [],
    );
}

function inline(text: string, key = "i"): ReactNode[] {
    const out: ReactNode[] = [];
    const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*|_[^_\s][^_]*_)/g;
    let last = 0;
    let n = 0;
    for (const m of text.matchAll(pattern)) {
        const token = m[0];
        const at = m.index ?? 0;
        if (at > last) out.push(text.slice(last, at));
        const k = `${key}-${n++}`;
        if (token.startsWith("**")) {
            out.push(
                <strong key={k} className="figure font-semibold text-ink">
                    {token.slice(2, -2)}
                </strong>,
            );
        } else if (token.startsWith("`")) {
            out.push(
                <code key={k} className="rounded bg-surface-sunk px-1 py-0.5 text-[0.9em]">
                    {token.slice(1, -1)}
                </code>,
            );
        } else {
            out.push(<em key={k}>{token.slice(1, -1)}</em>);
        }
        last = at + token.length;
    }
    if (last < text.length) out.push(text.slice(last));
    return out;
}

export function Markdown({ source, compact = false }: { source: string; compact?: boolean }) {
    const blocks = parse(source);
    const gap = compact ? "mt-3" : "mt-4";
    return (
        <div className="text-[15px] leading-relaxed text-ink-muted [&>*:first-child]:mt-0">
            {blocks.map((b, i) => {
                switch (b.kind) {
                    case "heading":
                        return b.level === 2 ? (
                            <h2
                                key={i}
                                id={compact ? undefined : b.id}
                                className={`${compact ? "mt-4 text-base" : "mt-10 text-xl"} scroll-mt-24 font-semibold tracking-[-0.02em] text-ink`}
                            >
                                {inline(b.text, `h${i}`)}
                            </h2>
                        ) : (
                            <h3 key={i} className="mt-6 text-base font-semibold text-ink">
                                {inline(b.text, `h${i}`)}
                            </h3>
                        );
                    case "paragraph":
                        return (
                            <p key={i} className={gap}>
                                {inline(b.text, `p${i}`)}
                            </p>
                        );
                    case "list": {
                        const Tag = b.ordered ? "ol" : "ul";
                        return (
                            <Tag
                                key={i}
                                className={`${gap} space-y-2 pl-5 ${b.ordered ? "list-decimal marker:font-semibold marker:text-ink" : "list-disc marker:text-sky"}`}
                            >
                                {b.items.map((item, j) => (
                                    <li key={j} className="pl-1">
                                        {inline(item, `l${i}-${j}`)}
                                    </li>
                                ))}
                            </Tag>
                        );
                    }
                    case "table":
                        return (
                            <div
                                key={i}
                                className={`${gap} overflow-x-auto rounded-[var(--radius-control)] ring-1 ring-line`}
                            >
                                <table className="figure w-full min-w-[480px] text-left text-sm">
                                    <thead className="bg-surface-sunk text-xs text-ink-muted">
                                        <tr>
                                            {b.header.map((h, j) => (
                                                <th key={j} scope="col" className="px-3 py-2 font-medium">
                                                    {inline(h, `th${i}-${j}`)}
                                                </th>
                                            ))}
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {b.rows.map((row, r) => (
                                            <tr key={r} className="border-t border-line">
                                                {row.map((c, j) => (
                                                    <td key={j} className="px-3 py-2 text-ink">
                                                        {inline(c, `td${i}-${r}-${j}`)}
                                                    </td>
                                                ))}
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        );
                }
            })}
        </div>
    );
}
