"use client";

import React from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";

interface MarkdownRendererProps {
  content: string;
  onPageClick?: (page: number) => void;
}

export default function MarkdownRenderer({ content, onPageClick }: MarkdownRendererProps) {
  // Convert [Page 12] into clickable markdown links #page-12 when onPageClick is provided
  const processedContent = onPageClick
    ? content.replace(/\[Page\s+(\d+)\]/gi, "[Page $1](#page-$1)")
    : content;

  return (
    <div className="lm-prose text-slate-800 text-[14.5px]">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
        components={{
          a: ({ href, children, ...props }) => {
            if (href && href.startsWith("#page-") && onPageClick) {
              const pg = parseInt(href.replace("#page-", ""), 10);
              return (
                <button
                  type="button"
                  onClick={() => onPageClick(pg)}
                  className="inline-flex items-center px-1.5 py-0.5 mx-0.5 rounded bg-emerald-100 text-emerald-800 text-xs font-semibold hover:bg-emerald-200 transition-colors"
                  title={`Jump PDF viewer to Page ${pg}`}
                >
                  {children}
                </button>
              );
            }
            return (
              <a
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="text-emerald-700 underline hover:text-emerald-900"
                {...props}
              >
                {children}
              </a>
            );
          },
        }}
      >
        {processedContent}
      </ReactMarkdown>
    </div>
  );
}
