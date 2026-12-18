import { marked } from './vendor/marked.js';

// 只保留回答所需的排版元素，不接受内联样式、表单或嵌入内容。
const allowed = {
    ALLOWED_TAGS: [
        'p', 'br', 'hr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'strong', 'em', 'del',
        'ul', 'ol', 'li', 'blockquote', 'code', 'pre', 'a',
        'table', 'thead', 'tbody', 'tr', 'th', 'td',
    ],
    ALLOWED_ATTR: ['href', 'title', 'align', 'start'],
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
    RETURN_DOM_FRAGMENT: true,
};

export function renderAnswer(node, text) {
    if (!window.DOMPurify?.isSupported) {
        node.textContent = text;
        return;
    }
    try {
        const html = marked.parse(text, { gfm: true, breaks: true });
        const fragment = DOMPurify.sanitize(html, allowed);
        for (const link of fragment.querySelectorAll('a[href]')) {
            if (!['http:', 'https:'].includes(link.protocol)) link.removeAttribute('href');
            else {
                link.target = '_blank';
                link.rel = 'noopener noreferrer';
            }
        }
        // 流式更新时保留用户正在查看的表格列。
        const offsets = Array.from(node.querySelectorAll('.table-scroll'), el => el.scrollLeft);
        const wrappers = Array.from(fragment.querySelectorAll('table'), table => {
            const wrapper = document.createElement('div');
            wrapper.className = 'table-scroll';
            wrapper.tabIndex = 0;
            table.replaceWith(wrapper);
            wrapper.append(table);
            return wrapper;
        });
        node.classList.add('answer');
        node.replaceChildren(fragment);
        offsets.forEach((left, index) => {
            if (left && wrappers[index]) wrappers[index].scrollLeft = left;
        });
    } catch (error) {
        node.classList.remove('answer');
        node.textContent = text;
        console.warn('回复暂以纯文本展示', error);
    }
}
