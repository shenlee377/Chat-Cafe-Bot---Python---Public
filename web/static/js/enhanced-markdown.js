/**
 * Enhanced Markdown Functionality with Prism.js Integration
 */

(function() {
    'use strict';

    // Wait for DOM to be ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initEnhancedMarkdown);
    } else {
        initEnhancedMarkdown();
    }

    function initEnhancedMarkdown() {
        // Initialize all enhanced markdown features
        initCodeBlocks();
        initCopyButtons();
        initImageModal();
        initTableEnhancements();
        initExternalLinks();
        initMathJax();
        initMermaid();
    }

    function initCodeBlocks() {
        const codeBlocks = document.querySelectorAll('pre code');
        
        codeBlocks.forEach(block => {
            const pre = block.parentElement;
            
            // Auto-detect language if not specified
            if (!pre.classList.contains('language-') && !block.classList.length) {
                const detectedLang = detectLanguage(block.textContent);
                if (detectedLang) {
                    pre.classList.add(`language-${detectedLang}`);
                    block.classList.add(`language-${detectedLang}`);
                }
            }

            // Extract language name for display
            const langClass = Array.from(pre.classList).find(cls => cls.startsWith('language-'));
            if (langClass) {
                const language = langClass.replace('language-', '');
                pre.setAttribute('data-language', language);
            }

            // Add copy button
            addCopyButton(pre, block.textContent);
        });

        // Highlight code with Prism.js if available
        if (typeof Prism !== 'undefined') {
            Prism.highlightAll();
        }
    }

    function detectLanguage(code) {
        const trimmed = code.trim();
        
        // Python patterns
        if (/^\s*(def |class |import |from |if __name__|print\()/m.test(trimmed)) {
            return 'python';
        }
        
        // JavaScript patterns
        if (/^\s*(function |const |let |var |import |export |console\.log)/m.test(trimmed)) {
            return 'javascript';
        }
        
        // Java patterns
        if (/^\s*(public class |package |import java\.|System\.out)/m.test(trimmed)) {
            return 'java';
        }
        
        // C/C++ patterns
        if (/^\s*(#include|int main\(|printf\(|cout <<)/m.test(trimmed)) {
            return /iostream|cout/.test(trimmed) ? 'cpp' : 'c';
        }
        
        // HTML patterns
        if (/^\s*<!DOCTYPE html|<html|<\/html>/i.test(trimmed)) {
            return 'html';
        }
        
        // CSS patterns
        if (/^\s*(@import|@media|\.[a-zA-Z][\w-]*\s*{|#[a-zA-Z][\w-]*\s*{)/m.test(trimmed)) {
            return 'css';
        }
        
        // SQL patterns
        if (/^\s*(SELECT|INSERT|UPDATE|DELETE|CREATE|DROP|ALTER)/i.test(trimmed)) {
            return 'sql';
        }
        
        // JSON patterns
        if (/^\s*[\[{]/.test(trimmed) && /[\]}]\s*$/.test(trimmed)) {
            try {
                JSON.parse(trimmed);
                return 'json';
            } catch (e) {
                // Not valid JSON
            }
        }
        
        // Shell/Bash patterns
        if (/^\s*(#!/bin/bash|#!/bin/sh|\$ |# |sudo |apt |npm |pip )/m.test(trimmed)) {
            return 'bash';
        }

        return null;
    }

    function addCopyButton(pre, code) {
        const button = document.createElement('button');
        button.className = 'copy-button';
        button.innerHTML = '<i class="fas fa-copy"></i> Copy';
        button.setAttribute('aria-label', 'Copy code to clipboard');
        
        button.addEventListener('click', async () => {
            try {
                await navigator.clipboard.writeText(code);
                button.innerHTML = '<i class="fas fa-check"></i> Copied!';
                button.classList.add('copied');
                
                setTimeout(() => {
                    button.innerHTML = '<i class="fas fa-copy"></i> Copy';
                    button.classList.remove('copied');
                }, 2000);
            } catch (err) {
                console.error('Failed to copy code:', err);
                // Fallback for older browsers
                fallbackCopyText(code);
                button.innerHTML = '<i class="fas fa-check"></i> Copied!';
                button.classList.add('copied');
                
                setTimeout(() => {
                    button.innerHTML = '<i class="fas fa-copy"></i> Copy';
                    button.classList.remove('copied');
                }, 2000);
            }
        });

        pre.appendChild(button);
    }

    function fallbackCopyText(text) {
        const textArea = document.createElement('textarea');
        textArea.value = text;
        textArea.style.position = 'fixed';
        textArea.style.left = '-999999px';
        textArea.style.top = '-999999px';
        document.body.appendChild(textArea);
        textArea.focus();
        textArea.select();
        
        try {
            document.execCommand('copy');
        } catch (err) {
            console.error('Fallback copy failed:', err);
        }
        
        document.body.removeChild(textArea);
    }

    function initCopyButtons() {
        // This is handled in initCodeBlocks, but we keep it for potential future use
        document.addEventListener('click', (e) => {
            if (e.target.classList.contains('copy-button') || e.target.closest('.copy-button')) {
                e.preventDefault();
                // Copy functionality is handled in addCopyButton
            }
        });
    }

    function initImageModal() {
        const images = document.querySelectorAll('.note-content img');
        
        images.forEach(img => {
            img.style.cursor = 'pointer';
            img.addEventListener('click', () => {
                openImageModal(img);
            });
        });
    }

    function openImageModal(img) {
        // Create modal overlay
        const modal = document.createElement('div');
        modal.style.cssText = `
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0, 0, 0, 0.9);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 9999;
            cursor: pointer;
        `;

        // Create modal image
        const modalImg = document.createElement('img');
        modalImg.src = img.src;
        modalImg.alt = img.alt;
        modalImg.style.cssText = `
            max-width: 90%;
            max-height: 90%;
            object-fit: contain;
            border-radius: 8px;
            box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
        `;

        // Create close button
        const closeBtn = document.createElement('button');
        closeBtn.innerHTML = '×';
        closeBtn.style.cssText = `
            position: absolute;
            top: 20px;
            right: 20px;
            background: rgba(255, 255, 255, 0.2);
            border: none;
            color: white;
            font-size: 2rem;
            width: 40px;
            height: 40px;
            border-radius: 50%;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            backdrop-filter: blur(10px);
        `;

        modal.appendChild(modalImg);
        modal.appendChild(closeBtn);
        document.body.appendChild(modal);

        // Close modal events
        modal.addEventListener('click', closeModal);
        closeBtn.addEventListener('click', closeModal);
        document.addEventListener('keydown', handleEscapeKey);

        function closeModal() {
            document.body.removeChild(modal);
            document.removeEventListener('keydown', handleEscapeKey);
        }

        function handleEscapeKey(e) {
            if (e.key === 'Escape') {
                closeModal();
            }
        }
    }

    function initTableEnhancements() {
        const tables = document.querySelectorAll('.note-content table');
        
        tables.forEach(table => {
            // Add responsive wrapper
            if (!table.parentElement.classList.contains('table-responsive')) {
                const wrapper = document.createElement('div');
                wrapper.className = 'table-responsive';
                wrapper.style.cssText = `
                    overflow-x: auto;
                    margin: 1.5rem 0;
                    border-radius: 12px;
                    box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
                `;
                
                table.parentNode.insertBefore(wrapper, table);
                wrapper.appendChild(table);
            }

            // Add hover effects to rows
            const rows = table.querySelectorAll('tbody tr');
            rows.forEach(row => {
                row.addEventListener('mouseenter', () => {
                    row.style.background = 'rgba(97, 218, 251, 0.1)';
                });
                
                row.addEventListener('mouseleave', () => {
                    row.style.background = '';
                });
            });
        });
    }

    function initExternalLinks() {
        const links = document.querySelectorAll('.note-content a[href^="http"]');
        
        links.forEach(link => {
            // Add external link indicator
            if (!link.hostname || link.hostname !== window.location.hostname) {
                link.setAttribute('target', '_blank');
                link.setAttribute('rel', 'noopener noreferrer');
                
                // Add external link icon
                const icon = document.createElement('i');
                icon.className = 'fas fa-external-link-alt';
                icon.style.cssText = `
                    margin-left: 0.25rem;
                    font-size: 0.8em;
                    opacity: 0.7;
                `;
                link.appendChild(icon);
            }
        });
    }

    function initMathJax() {
        // Load math extension if math content is detected
        const mathElements = document.querySelectorAll('.note-content .math, .note-content [data-math]');
        const dollarSigns = document.body.textContent.includes('$') || document.body.textContent.includes('\\(');
        
        if ((mathElements.length > 0 || dollarSigns) && typeof MathExtension !== 'undefined') {
            MathExtension.loadMathJax();
        }
    }

    function initMermaid() {
        // Load mermaid extension if mermaid content is detected
        const mermaidElements = document.querySelectorAll('.note-content .mermaid, .note-content code.language-mermaid, .note-content [data-mermaid]');
        
        if (mermaidElements.length > 0 && typeof MermaidExtension !== 'undefined') {
            MermaidExtension.initMermaid();
        }
    }

    // Utility function to debounce events
    function debounce(func, wait) {
        let timeout;
        return function executedFunction(...args) {
            const later = () => {
                clearTimeout(timeout);
                func(...args);
            };
            clearTimeout(timeout);
            timeout = setTimeout(later, wait);
        };
    }

    // Expose functions globally for potential external use
    window.EnhancedMarkdown = {
        initCodeBlocks,
        initCopyButtons,
        initImageModal,
        initTableEnhancements,
        initExternalLinks,
        initMathJax,
        initMermaid,
        detectLanguage
    };

})();