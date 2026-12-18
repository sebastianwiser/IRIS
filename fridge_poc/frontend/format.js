// Render a small, safe subset of Markdown without interpreting model output as HTML.
function formatAnswer(container, text) {
  container.replaceChildren();
  const lines = text.replace(/\r\n?/g, '\n').split('\n');
  let list = null;

  function inline(parent, content) {
    const pattern = /(\*\*([^*\n]+)\*\*|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\))/g;
    let position = 0;
    for (const match of content.matchAll(pattern)) {
      parent.append(document.createTextNode(content.slice(position, match.index)));
      if (match[2]) {
        const strong = document.createElement('strong');
        strong.textContent = match[2];
        parent.append(strong);
      } else {
        const link = document.createElement('a');
        link.textContent = match[3];
        link.href = match[4];
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        parent.append(link);
      }
      position = match.index + match[0].length;
    }
    parent.append(document.createTextNode(content.slice(position)));
  }

  for (const line of lines) {
    if (!line.trim()) { list = null; continue; }
    const bullet = line.match(/^\s*[-*]\s+(.+)$/);
    const numbered = line.match(/^\s*\d+\.\s+(.+)$/);
    const type = bullet ? 'ul' : numbered ? 'ol' : null;
    if (type) {
      if (!list || list.tagName.toLowerCase() !== type) {
        list = document.createElement(type);
        container.append(list);
      }
      const item = document.createElement('li');
      inline(item, (bullet || numbered)[1]);
      list.append(item);
    } else {
      list = null;
      const paragraph = document.createElement('p');
      inline(paragraph, line);
      container.append(paragraph);
    }
  }
}

if (typeof module !== 'undefined') module.exports = {formatAnswer};
