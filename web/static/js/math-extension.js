/**
 * Math Extension for Enhanced Markdown
 * Adds MathJax support for mathematical equations
 */

(function() {
    'use strict';

    // MathJax configuration
    window.MathJax = {
        tex: {
            inlineMath: [['$', '$'], ['\\(', '\\)']],
            displayMath: [['$$', '$$'], ['\\[', '\\]']],
            processEscapes: true,
            processEnvironments: true,
            packages: {'[+]': ['ams', 'color', 'cancel']}
        },
        options: {
            skipHtmlTags: ['script', 'noscript', 'style', 'textarea', 'pre', 'code'],
            ignoreHtmlClass: 'no-math'
        },
        svg: {
            fontCache: 'global',
            scale: 1.2
        },
        startup: {
            ready: () => {
                MathJax.startup.defaultReady();
                console.log('✓ MathJax loaded and ready');
            }
        }
    };

    function loadMathJax() {
        // Check if math content exists
        const mathElements = document.querySelectorAll('.note-content [data-math], .note-content .math, .note-content .mathjax');
        const dollarSigns = document.body.textContent.includes('$') || document.body.textContent.includes('\\(');
        
        if (mathElements.length > 0 || dollarSigns) {
            const script = document.createElement('script');
            script.src = 'https://polyfill.io/v3/polyfill.min.js?features=es6';
            script.onload = () => {
                const mathJaxScript = document.createElement('script');
                mathJaxScript.src = 'https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-mml-chtml.js';
                mathJaxScript.async = true;
                mathJaxScript.onload = () => {
                    // Process any existing math
                    if (typeof MathJax !== 'undefined') {
                        MathJax.typesetPromise();
                    }
                };
                document.head.appendChild(mathJaxScript);
            };
            document.head.appendChild(script);
        }
    }

    // Load MathJax when DOM is ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', loadMathJax);
    } else {
        loadMathJax();
    }

    // Export for global access
    window.MathExtension = {
        loadMathJax,
        rerenderMath: () => {
            if (typeof MathJax !== 'undefined') {
                MathJax.typesetPromise();
            }
        }
    };

})();