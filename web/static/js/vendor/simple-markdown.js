/**
 * Enhanced Markdown Parser
 * Advanced markdown parser with syntax highlighting and extended features
 */

class SimpleMarkdownParser {
    constructor() {
        // Language mapping for better language detection and display names
        this.languageMap = {
            'py': 'python',
            'js': 'javascript',
            'ts': 'typescript',
            'cpp': 'c++',
            'c++': 'c++',
            'cxx': 'c++',
            'cc': 'c++',
            'h': 'c',
            'hpp': 'c++',
            'java': 'java',
            'cs': 'csharp',
            'php': 'php',
            'rb': 'ruby',
            'go': 'go',
            'rs': 'rust',
            'sh': 'bash',
            'bash': 'bash',
            'zsh': 'bash',
            'ps1': 'powershell',
            'sql': 'sql',
            'html': 'html',
            'css': 'css',
            'scss': 'scss',
            'sass': 'sass',
            'json': 'json',
            'xml': 'xml',
            'yaml': 'yaml',
            'yml': 'yaml',
            'md': 'markdown',
            'markdown': 'markdown'
        };

        this.rules = [
            // Headers (enhanced with more levels)
            { regex: /^###### (.*$)/gm, replacement: '<h6>$1</h6>' },
            { regex: /^##### (.*$)/gm, replacement: '<h5>$1</h5>' },
            { regex: /^#### (.*$)/gm, replacement: '<h4>$1</h4>' },
            { regex: /^### (.*$)/gm, replacement: '<h3>$1</h3>' },
            { regex: /^## (.*$)/gm, replacement: '<h2>$1</h2>' },
            { regex: /^# (.*$)/gm, replacement: '<h1>$1</h1>' },
            
            // Code blocks with enhanced language support
            { regex: /```(\w*)\n([\s\S]*?)```/g, replacement: (match, lang, code) => {
                const trimmedCode = code.trim();
                const escapedCode = this.escapeHtml(trimmedCode);
                const normalizedLang = this.normalizeLanguage(lang);
                const displayLang = this.getDisplayLanguage(normalizedLang);
                const langClass = normalizedLang ? `language-${normalizedLang}` : 'language-none';
                
                return `<div class="code-container">
                    <div class="code-header">
                        <span class="code-language">${displayLang}</span>
                        <button class="copy-btn" data-language="${normalizedLang}">
                            <i class="fas fa-copy"></i> 複製
                        </button>
                    </div>
                    <pre class="code-block" data-language="${normalizedLang}"><code class="${langClass}" data-language="${normalizedLang}">${escapedCode}</code></pre>
                </div>`;
            }},
            
            // Inline code
            { regex: /`([^`]+)`/g, replacement: '<code class="inline-code">$1</code>' },
            
            // Strikethrough
            { regex: /~~(.*?)~~/g, replacement: '<del>$1</del>' },
            
            // Bold text
            { regex: /\*\*(.*?)\*\*/g, replacement: '<strong>$1</strong>' },
            
            // Italic text
            { regex: /\*(.*?)\*/g, replacement: '<em>$1</em>' },
            
            // Links with enhanced handling
            { regex: /\[([^\]]+)\]\(([^)]+)\)/g, replacement: '<a href="$2" target="_blank" rel="noopener noreferrer">$1 <i class="fas fa-external-link-alt fa-sm"></i></a>' },
            
            // Task lists
            { regex: /^- \[x\] (.*)$/gm, replacement: '<li class="task-list-item completed"><input type="checkbox" checked disabled> $1</li>' },
            { regex: /^- \[ \] (.*)$/gm, replacement: '<li class="task-list-item"><input type="checkbox" disabled> $1</li>' },
            
            // Ordered lists (numbered)
            { regex: /^\d+\. (.*)$/gm, replacement: '<li class="ordered-list-item">$1</li>' },
            
            // Unordered lists
            { regex: /^\- (.*)$/gm, replacement: '<li>$1</li>' },
            
            // Tables (basic support)
            { regex: /^\|(.+)\|$/gm, replacement: (match, content) => {
                const cells = content.split('|').map(cell => cell.trim()).filter(cell => cell);
                return '<tr>' + cells.map(cell => `<td>${cell}</td>`).join('') + '</tr>';
            }},
            
            // Blockquotes
            { regex: /^> (.*)$/gm, replacement: '<blockquote>$1</blockquote>' },
            
            // Horizontal rules
            { regex: /^---$/gm, replacement: '<hr>' },
            { regex: /^\*\*\*$/gm, replacement: '<hr>' },
            
            // Line breaks
            { regex: /\n\n/g, replacement: '</p><p>' },
            { regex: /\n/g, replacement: '<br>' }
        ];
    }

    normalizeLanguage(lang) {
        if (!lang) return '';
        const normalized = lang.toLowerCase();
        return this.languageMap[normalized] || normalized;
    }

    getDisplayLanguage(lang) {
        if (!lang) return '純文字';
        
        const displayNames = {
            'python': 'Python',
            'javascript': 'JavaScript',
            'typescript': 'TypeScript',
            'c': 'C',
            'c++': 'C++',
            'java': 'Java',
            'csharp': 'C#',
            'php': 'PHP',
            'ruby': 'Ruby',
            'go': 'Go',
            'rust': 'Rust',
            'bash': 'Bash',
            'powershell': 'PowerShell',
            'sql': 'SQL',
            'html': 'HTML',
            'css': 'CSS',
            'scss': 'SCSS',
            'sass': 'Sass',
            'json': 'JSON',
            'xml': 'XML',
            'yaml': 'YAML',
            'markdown': 'Markdown'
        };
        
        return displayNames[lang] || lang.toUpperCase();
    }
    
    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
    
    wrapLists(html) {
        // Wrap consecutive <li> elements in <ul> tags
        html = html.replace(/(<li(?!.*class="task-list-item").*?>.*?<\/li>)(\s*<li(?!.*class="task-list-item").*?>.*?<\/li>)*/g, (match) => {
            return '<ul>' + match + '</ul>';
        });
        
        // Wrap consecutive ordered list items in <ol> tags
        html = html.replace(/(<li class="ordered-list-item">.*?<\/li>)(\s*<li class="ordered-list-item">.*?<\/li>)*/g, (match) => {
            const cleanMatch = match.replace(/ class="ordered-list-item"/g, '');
            return '<ol>' + cleanMatch + '</ol>';
        });
        
        // Wrap consecutive task list items in task lists
        html = html.replace(/(<li class="task-list-item[^"]*">.*?<\/li>)(\s*<li class="task-list-item[^"]*">.*?<\/li>)*/g, (match) => {
            return '<ul class="task-list">' + match + '</ul>';
        });
        
        return html;
    }
    
    wrapTables(html) {
        // Wrap consecutive <tr> elements in <table> tags
        return html.replace(/(<tr>.*?<\/tr>)(\s*<tr>.*?<\/tr>)*/g, (match) => {
            return '<table class="markdown-table">' + match + '</table>';
        });
    }
    
    parse(markdown) {
        if (!markdown) return '';
        
        let html = markdown;
        
        // Apply rules
        for (const rule of this.rules) {
            if (typeof rule.replacement === 'function') {
                html = html.replace(rule.regex, rule.replacement);
            } else {
                html = html.replace(rule.regex, rule.replacement);
            }
        }
        
        // Wrap content in paragraphs
        html = '<p>' + html + '</p>';
        
        // Clean up empty paragraphs
        html = html.replace(/<p><\/p>/g, '');
        html = html.replace(/<p>\s*<\/p>/g, '');
        
        // Handle lists properly
        html = this.wrapLists(html);
        
        // Handle tables properly
        html = this.wrapTables(html);
        
        // Fix paragraph wrapping around block elements
        html = html.replace(/<p>(<h[1-6]>.*?<\/h[1-6]>)<\/p>/g, '$1');
        html = html.replace(/<p>(<div class="code-container">[\s\S]*?<\/div>)<\/p>/g, '$1');
        html = html.replace(/<p>(<ul>.*?<\/ul>)<\/p>/g, '$1');
        html = html.replace(/<p>(<ol>.*?<\/ol>)<\/p>/g, '$1');
        html = html.replace(/<p>(<ul class="task-list">.*?<\/ul>)<\/p>/g, '$1');
        html = html.replace(/<p>(<table.*?<\/table>)<\/p>/g, '$1');
        html = html.replace(/<p>(<blockquote>.*?<\/blockquote>)<\/p>/g, '$1');
        html = html.replace(/<p>(<hr>)<\/p>/g, '$1');
        
        return html.trim();
    }
}

// Export for use
window.SimpleMarkdownParser = SimpleMarkdownParser;

// Enhanced copy-to-clipboard functionality
function addCopyButtons() {
    const codeContainers = document.querySelectorAll('.code-container');
    
    codeContainers.forEach(container => {
        const copyBtn = container.querySelector('.copy-btn');
        if (!copyBtn || copyBtn.hasAttribute('data-initialized')) return; // Already initialized
        
        const codeBlock = container.querySelector('code');
        if (!codeBlock) return;
        
        const language = copyBtn.getAttribute('data-language') || 'text';
        
        copyBtn.addEventListener('click', function() {
            const text = codeBlock.textContent || codeBlock.innerText;
            
            // Visual feedback
            const originalHTML = copyBtn.innerHTML;
            const originalBg = copyBtn.style.backgroundColor;
            const originalColor = copyBtn.style.color;
            
            copyBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 複製中...';
            copyBtn.disabled = true;
            
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(text).then(() => {
                    showCopySuccess(copyBtn, originalHTML, language);
                }).catch(() => {
                    fallbackCopy(text, copyBtn, originalHTML, language);
                });
            } else {
                fallbackCopy(text, copyBtn, originalHTML, language);
            }
        });
        
        copyBtn.setAttribute('data-initialized', 'true');
    });
    
    // Also handle legacy code blocks that don't have the new structure
    const legacyCodeBlocks = document.querySelectorAll('pre.code-block:not(.code-container pre)');
    
    legacyCodeBlocks.forEach(pre => {
        if (pre.querySelector('.copy-btn')) return; // Already added
        
        const code = pre.querySelector('code');
        if (!code) return;
        
        const copyBtn = document.createElement('button');
        copyBtn.innerHTML = '<i class="fas fa-copy"></i> 複製';
        copyBtn.className = 'copy-btn legacy-copy-btn';
        copyBtn.style.cssText = `
            position: absolute;
            top: 0.5rem;
            right: 0.5rem;
            background: rgba(255,255,255,0.1);
            border: 1px solid rgba(255,255,255,0.2);
            color: #fff;
            padding: 0.4rem 0.8rem;
            border-radius: 4px;
            font-size: 0.8rem;
            cursor: pointer;
            transition: all 0.2s ease;
            z-index: 10;
            font-family: system-ui, -apple-system, sans-serif;
        `;
        
        pre.style.position = 'relative';
        pre.style.paddingTop = '2.5rem';
        
        copyBtn.addEventListener('click', function() {
            const text = code.textContent || code.innerText;
            const originalHTML = copyBtn.innerHTML;
            
            copyBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
            copyBtn.disabled = true;
            
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(text).then(() => {
                    showCopySuccess(copyBtn, originalHTML);
                }).catch(() => {
                    fallbackCopy(text, copyBtn, originalHTML);
                });
            } else {
                fallbackCopy(text, copyBtn, originalHTML);
            }
        });
        
        pre.appendChild(copyBtn);
    });
}

function showCopySuccess(button, originalHTML, language) {
    button.innerHTML = '<i class="fas fa-check"></i> 已複製!';
    button.style.background = 'rgba(34, 197, 94, 0.2)';
    button.style.borderColor = 'rgba(34, 197, 94, 0.4)';
    button.style.color = '#22c55e';
    button.disabled = false;
    
    // Show language-specific message if available
    if (language && language !== 'text' && language !== '') {
        console.log(`${language} 程式碼已複製到剪貼簿`);
    }
    
    setTimeout(() => {
        button.innerHTML = originalHTML;
        button.style.background = '';
        button.style.borderColor = '';
        button.style.color = '';
    }, 2500);
}

function fallbackCopy(text, button, originalHTML, language) {
    const textArea = document.createElement('textarea');
    textArea.value = text;
    textArea.style.position = 'fixed';
    textArea.style.top = '-999999px';
    textArea.style.left = '-999999px';
    document.body.appendChild(textArea);
    textArea.focus();
    textArea.select();
    
    try {
        const successful = document.execCommand('copy');
        if (successful) {
            showCopySuccess(button, originalHTML, language);
        } else {
            showCopyError(button, originalHTML);
        }
    } catch (err) {
        console.error('複製失敗:', err);
        showCopyError(button, originalHTML);
    }
    
    document.body.removeChild(textArea);
}

function showCopyError(button, originalHTML) {
    button.innerHTML = '<i class="fas fa-exclamation-triangle"></i> 複製失敗';
    button.style.background = 'rgba(239, 68, 68, 0.2)';
    button.style.borderColor = 'rgba(239, 68, 68, 0.4)';
    button.style.color = '#ef4444';
    button.disabled = false;
    
    setTimeout(() => {
        button.innerHTML = originalHTML;
        button.style.background = '';
        button.style.borderColor = '';
        button.style.color = '';
    }, 3000);
}

// Initialize when DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
        setTimeout(addCopyButtons, 100);
    });
} else {
    setTimeout(addCopyButtons, 100);
}