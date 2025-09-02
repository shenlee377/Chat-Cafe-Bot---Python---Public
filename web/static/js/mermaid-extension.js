/**
 * Mermaid Extension for Enhanced Markdown
 * Adds support for diagrams and flowcharts using Mermaid.js
 */

(function() {
    'use strict';

    function initMermaid() {
        // Check if mermaid elements exist
        const mermaidElements = document.querySelectorAll('.language-mermaid, .mermaid, [data-mermaid]');
        
        if (mermaidElements.length === 0) {
            return; // No mermaid content found
        }

        // Load Mermaid.js
        const script = document.createElement('script');
        script.src = 'https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js';
        script.onload = () => {
            // Configure Mermaid for dark theme
            mermaid.initialize({
                theme: 'dark',
                startOnLoad: false,
                flowchart: {
                    curve: 'basis',
                    padding: 20
                },
                sequence: {
                    diagramMarginX: 50,
                    diagramMarginY: 10,
                    actorMargin: 50,
                    width: 150,
                    height: 65,
                    boxMargin: 10,
                    boxTextMargin: 5,
                    noteMargin: 10,
                    messageMargin: 35
                },
                gantt: {
                    gridLineStartPadding: 350,
                    fontSize: 11,
                    fontFamily: '"JetBrains Mono", "Fira Code", monospace'
                }
            });

            // Process each mermaid element
            mermaidElements.forEach((element, index) => {
                processMermaidElement(element, index);
            });

            console.log('✓ Mermaid diagrams rendered');
        };
        
        script.onerror = () => {
            console.error('Failed to load Mermaid.js');
        };
        
        document.head.appendChild(script);
    }

    function processMermaidElement(element, index) {
        let mermaidCode = '';
        let container = element;

        // Handle different element types
        if (element.classList.contains('language-mermaid')) {
            // Code block with mermaid language
            mermaidCode = element.textContent;
            
            // Create a new container for the diagram
            const diagramContainer = document.createElement('div');
            diagramContainer.className = 'mermaid-diagram';
            diagramContainer.style.cssText = `
                background: #1a1a1a;
                border: 1px solid #333;
                border-radius: 12px;
                padding: 1rem;
                margin: 1.5rem 0;
                text-align: center;
                box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
            `;
            
            // Replace the code block with the diagram container
            const pre = element.closest('pre');
            if (pre) {
                pre.parentNode.insertBefore(diagramContainer, pre);
                pre.style.display = 'none'; // Hide the original code block
                container = diagramContainer;
            }
        } else {
            // Direct mermaid element
            mermaidCode = element.textContent || element.innerHTML;
        }

        if (!mermaidCode.trim()) {
            return;
        }

        // Generate unique ID for the diagram
        const diagramId = `mermaid-diagram-${index}-${Date.now()}`;
        container.id = diagramId;

        // Render the diagram
        try {
            mermaid.render(diagramId + '-svg', mermaidCode).then(({svg}) => {
                container.innerHTML = svg;
                
                // Add a toggle button to show/hide source code
                if (element.classList.contains('language-mermaid')) {
                    addSourceToggle(container, mermaidCode);
                }
                
                // Style the SVG
                const svgElement = container.querySelector('svg');
                if (svgElement) {
                    svgElement.style.cssText = `
                        max-width: 100%;
                        height: auto;
                        background: transparent;
                    `;
                }
            }).catch(error => {
                console.error('Mermaid rendering error:', error);
                container.innerHTML = `
                    <div style="color: #e74c3c; padding: 1rem; text-align: center; border: 1px solid #e74c3c; border-radius: 8px; background: rgba(231, 76, 60, 0.1);">
                        <i class="fas fa-exclamation-triangle"></i>
                        Diagram rendering failed: ${error.message}
                    </div>
                `;
            });
        } catch (error) {
            console.error('Mermaid error:', error);
            container.innerHTML = `
                <div style="color: #e74c3c; padding: 1rem; text-align: center;">
                    Error: Failed to render diagram
                </div>
            `;
        }
    }

    function addSourceToggle(container, sourceCode) {
        const toggleBtn = document.createElement('button');
        toggleBtn.className = 'mermaid-source-toggle';
        toggleBtn.innerHTML = '<i class="fas fa-code"></i> Show Source';
        toggleBtn.style.cssText = `
            position: absolute;
            top: 0.5rem;
            right: 0.5rem;
            background: rgba(97, 218, 251, 0.1);
            border: 1px solid rgba(97, 218, 251, 0.3);
            color: #61dafb;
            padding: 0.375rem 0.75rem;
            border-radius: 6px;
            font-size: 0.75rem;
            cursor: pointer;
            transition: all 0.2s ease;
            z-index: 10;
        `;

        container.style.position = 'relative';
        container.appendChild(toggleBtn);

        let isSourceVisible = false;
        
        toggleBtn.addEventListener('click', () => {
            if (isSourceVisible) {
                // Hide source, show diagram
                const sourceElement = container.querySelector('.mermaid-source');
                const svgElement = container.querySelector('svg');
                if (sourceElement) sourceElement.remove();
                if (svgElement) svgElement.style.display = 'block';
                toggleBtn.innerHTML = '<i class="fas fa-code"></i> Show Source';
                isSourceVisible = false;
            } else {
                // Show source, hide diagram
                const svgElement = container.querySelector('svg');
                if (svgElement) svgElement.style.display = 'none';
                
                const sourceElement = document.createElement('pre');
                sourceElement.className = 'mermaid-source';
                sourceElement.style.cssText = `
                    background: #2a2a2a;
                    color: #f8f9fa;
                    padding: 1rem;
                    border-radius: 8px;
                    margin: 0;
                    font-family: 'JetBrains Mono', 'Fira Code', monospace;
                    font-size: 0.875rem;
                    line-height: 1.5;
                    overflow-x: auto;
                `;
                sourceElement.textContent = sourceCode;
                container.appendChild(sourceElement);
                
                toggleBtn.innerHTML = '<i class="fas fa-chart-bar"></i> Show Diagram';
                isSourceVisible = true;
            }
        });

        // Hover effects
        toggleBtn.addEventListener('mouseenter', () => {
            toggleBtn.style.background = 'rgba(97, 218, 251, 0.2)';
            toggleBtn.style.borderColor = 'rgba(97, 218, 251, 0.5)';
        });

        toggleBtn.addEventListener('mouseleave', () => {
            toggleBtn.style.background = 'rgba(97, 218, 251, 0.1)';
            toggleBtn.style.borderColor = 'rgba(97, 218, 251, 0.3)';
        });
    }

    // Initialize when DOM is ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initMermaid);
    } else {
        initMermaid();
    }

    // Export for global access
    window.MermaidExtension = {
        initMermaid,
        processMermaidElement
    };

})();