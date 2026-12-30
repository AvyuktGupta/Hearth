// Small, safe markdown renderer for model replies. Everything is escaped first;
// only http(s) links become anchors.

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function inline(source) {
  // Code spans and links are set aside so emphasis markers inside them stay literal.
  const kept = [];
  const keep = (html) => `\u0000${kept.push(html) - 1}\u0000`;
  let text = source.replace(/(`+)([\s\S]*?[^`])\1(?!`)/g, (_, __, code) => keep(`<code>${escapeHtml(code.trim())}</code>`));
  text = text.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, label, url) =>
    keep(`<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(label)}</a>`)
  );
  text = escapeHtml(text)
    .replace(/\*\*(?=\S)([\s\S]*?\S)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^\w*])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?![\w*])/g, "$1<em>$2</em>")
    .replace(/(^|[^\w])_(?=[^\s_])([^_\n]*?[^\s_])_(?!\w)/g, "$1<em>$2</em>")
    .replace(/~~(?=\S)([\s\S]*?\S)~~/g, "<del>$1</del>");
  let previous;
  do {
    previous = text;
    text = text.replace(/\u0000(\d+)\u0000/g, (_, i) => kept[Number(i)] ?? "");
  } while (text !== previous);
  return text;
}

const LIST = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const FENCE = /^\s*(```+|~~~+)\s*([\w+#.-]*)/;
const TABLE_RULE = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;

function cells(line) {
  return line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((cell) => cell.trim());
}

function renderList(items) {
  // items: { indent, ordered, start, text }
  let html = "";
  let i = 0;
  while (i < items.length) {
    const { indent, ordered, start } = items[i];
    const tag = ordered ? "ol" : "ul";
    html += ordered && start !== 1 ? `<ol start="${start}">` : `<${tag}>`;
    while (i < items.length && items[i].indent <= indent && (items[i].indent < indent || items[i].ordered === ordered)) {
      const text = inline(items[i].text);
      const children = [];
      i++;
      while (i < items.length && items[i].indent > indent + 1) children.push(items[i++]);
      html += `<li>${text}${children.length ? renderList(children) : ""}</li>`;
    }
    html += `</${tag}>`;
  }
  return html;
}

export function renderMarkdown(source) {
  const lines = String(source ?? "").replaceAll("\u0000", "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  let i = 0;

  const startsBlock = (n) =>
    FENCE.test(lines[n]) ||
    /^#{1,6}\s/.test(lines[n]) ||
    /^\s*>/.test(lines[n]) ||
    /^\s*([-*_])(\s*\1){2,}\s*$/.test(lines[n]) ||
    LIST.test(lines[n]) ||
    (lines[n].includes("|") && TABLE_RULE.test(lines[n + 1] || "") && (lines[n + 1] || "").includes("-"));

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }

    const fence = FENCE.exec(line);
    if (fence) {
      const body = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith(fence[1])) body.push(lines[i++]);
      i++;
      out.push(
        `<figure class="code"><figcaption><span>${escapeHtml(fence[2] || "text")}</span>` +
          `<button class="copy-btn" type="button"><svg class="i" aria-hidden="true"><use href="#i-copy"/></svg><span>Copy</span></button></figcaption>` +
          `<pre><code>${escapeHtml(body.join("\n"))}</code></pre></figure>`
      );
      continue;
    }

    const heading = /^(#{1,6})\s+(.*?)\s*#*$/.exec(line);
    if (heading) {
      const level = Math.min(6, heading[1].length + 2);
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`);
      i++;
      continue;
    }

    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      out.push("<hr>");
      i++;
      continue;
    }

    if (/^\s*>/.test(line)) {
      const quote = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${renderMarkdown(quote.join("\n"))}</blockquote>`);
      continue;
    }

    if (line.includes("|") && (lines[i + 1] || "").includes("-") && TABLE_RULE.test(lines[i + 1])) {
      const head = cells(line);
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) rows.push(cells(lines[i++]));
      out.push(
        `<div class="table"><table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead>` +
          `<tbody>${rows.map((row) => `<tr>${head.map((_, n) => `<td>${inline(row[n] ?? "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
      );
      continue;
    }

    if (LIST.test(line)) {
      const items = [];
      while (i < lines.length) {
        const m = LIST.exec(lines[i]);
        if (m) {
          const ordered = /\d/.test(m[2]);
          items.push({ indent: m[1].replaceAll("\t", "    ").length, ordered, start: ordered ? parseInt(m[2], 10) : 1, text: m[3] });
          i++;
        } else if (lines[i].trim() && /^\s+/.test(lines[i]) && !FENCE.test(lines[i])) {
          items[items.length - 1].text += `\n${lines[i++].trim()}`;
        } else if (!lines[i].trim() && LIST.test(lines[i + 1] || "")) {
          i++;
        } else break;
      }
      out.push(renderList(items));
      continue;
    }

    const paragraph = [line];
    i++;
    while (i < lines.length && lines[i].trim() && !startsBlock(i)) paragraph.push(lines[i++]);
    out.push(`<p>${inline(paragraph.join("\n")).replaceAll("\n", "<br>")}</p>`);
  }
  return out.join("");
}
