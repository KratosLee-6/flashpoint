/** 渲染层 —— escape/markdown 的 strict TS 移植（逐行 escape，无 raw HTML 通道）。 */

export function escape(value: unknown): string {
  const MAP: Record<string, string> = {
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  };
  return String(value ?? '').replace(/[&<>"']/g, (c) => MAP[c] ?? c);
}

export function markdown(text: unknown): string {
  const lines = String(text).replace(/\r/g, '').split('\n');
  let code = false;
  let html = '';
  for (const line of lines) {
    if (line.startsWith('```')) {
      html += code ? '</code></pre>' : '<pre><code>';
      code = !code;
      continue;
    }
    if (code) {
      html += escape(line) + '\n';
      continue;
    }
    const safe = escape(line)
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    const h = line.match(/^(#{1,4})\s/);
    if (h?.[1]) {
      html += `<h${h[1].length + 1}>${safe.slice(h[1].length + 1)}</h${h[1].length + 1}>`;
    } else if (/^[-*] /.test(line)) {
      html += '<p class="md-bullet">• ' + safe.slice(2) + '</p>';
    } else if (line.startsWith('> ')) {
      html += '<blockquote>' + safe.slice(5) + '</blockquote>';
    } else if (/^---+$/.test(line)) {
      html += '<hr>';
    } else if (line.trim()) {
      html += '<p>' + safe + '</p>';
    }
  }
  return html + (code ? '</code></pre>' : '');
}
