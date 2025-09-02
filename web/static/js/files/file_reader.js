// file_reader.js
// 自動載入文字檔內容 (若存在 #text-preview 且帶 data-inline-url)
(function(){
	function qs(id){return document.getElementById(id);} 
	function enable(el){el.classList.remove('d-none');}
	
	function detectFileLanguage(filename, content) {
		const ext = filename.toLowerCase().split('.').pop();
		const langMap = {
			'js': 'javascript',
			'ts': 'typescript',
			'py': 'python',
			'java': 'java',
			'c': 'c',
			'cpp': 'cpp',
			'cc': 'cpp',
			'cxx': 'cpp',
			'cs': 'csharp',
			'go': 'go',
			'rs': 'rust',
			'php': 'php',
			'rb': 'ruby',
			'swift': 'swift',
			'kt': 'kotlin',
			'html': 'html',
			'htm': 'html',
			'css': 'css',
			'scss': 'scss',
			'sql': 'sql',
			'json': 'json',
			'xml': 'xml',
			'yaml': 'yaml',
			'yml': 'yaml',
			'sh': 'bash',
			'bash': 'bash',
			'md': 'markdown',
			'dockerfile': 'docker'
		};
		
		return langMap[ext] || null;
	}
	
	function applyLineNumbers(container){
		if(!container || container.dataset.lnApplied==='1') return;
		const raw = container.textContent.split(/\n/);
		// Preserve trailing newline
		if(container.textContent.endsWith('\n')) raw.push('');
		const frag = document.createDocumentFragment();
		raw.forEach(line=>{ const div=document.createElement('div'); div.className='l'; div.textContent=line; frag.appendChild(div); });
		container.innerHTML='';
		container.appendChild(frag);
		container.dataset.lnApplied='1';
	}

	function applySyntaxHighlighting(container, language, content, filename) {
		// Create a proper pre/code structure for Prism
		const pre = document.createElement('pre');
		const code = document.createElement('code');
		
		if (language) {
			pre.className = `language-${language} line-numbers`;
			code.className = `language-${language}`;
			pre.setAttribute('data-language', language);
		}
		
		code.textContent = content;
		pre.appendChild(code);
		
		// Add copy button
		const copyBtn = document.createElement('button');
		copyBtn.className = 'copy-button';
		copyBtn.innerHTML = '<i class="fas fa-copy"></i> Copy';
		copyBtn.onclick = async () => {
			try {
				await navigator.clipboard.writeText(content);
				copyBtn.innerHTML = '<i class="fas fa-check"></i> Copied!';
				copyBtn.classList.add('copied');
				setTimeout(() => {
					copyBtn.innerHTML = '<i class="fas fa-copy"></i> Copy';
					copyBtn.classList.remove('copied');
				}, 2000);
			} catch (err) {
				console.error('Copy failed:', err);
			}
		};
		pre.appendChild(copyBtn);
		
		// Replace container content
		container.innerHTML = '';
		container.appendChild(pre);
		container.classList.add('syntax-highlighted');
		
		// Trigger Prism highlighting if available
		if (typeof Prism !== 'undefined') {
			Prism.highlightElement(code);
		}
	}

	document.addEventListener('DOMContentLoaded', function(){
		const textEl = qs('text-preview');
		if(textEl){
			const url = textEl.getAttribute('data-inline-url');
			if(url){
				// Extract filename from URL or data attribute
				const filename = textEl.getAttribute('data-filename') || 
								 url.split('/').pop().split('?')[0] || 
								 '';
				
				fetch(url)
					.then(r=>{ if(!r.ok) throw new Error('HTTP '+r.status); return r.text(); })
					.then(t=>{ 
						textEl.classList.remove('loading-hint');
						textEl.dataset.original=t; // store for copy
						
						// Try to detect language for syntax highlighting
						const language = detectFileLanguage(filename, t);
						
						if (language && t.length < 100000) { // Don't highlight very large files
							applySyntaxHighlighting(textEl, language, t, filename);
						} else {
							textEl.textContent = t;
						}
					})
					.catch(err=>{ 
						textEl.classList.remove('loading-hint'); 
						textEl.textContent = '載入失敗: '+ err; 
						textEl.style.color='#f66'; 
					});
			}
		}

		// Viewer actions
		const viewer = qs('viewer');
		const actions = qs('viewerActions');
		if(!viewer || !actions) return;
		const kind = actions.dataset.fileKind;
		const inlineUrl = actions.dataset.inlineUrl;
		let zoom = 1;
		let wrap = false;
		let showLines = false;

		function updateZoomLabel(){
			const btn = actions.querySelector('[data-act="zoom-reset"]');
			if(btn) btn.textContent = Math.round(zoom*100)+'%';
		}

		function applyZoom(delta){
			zoom = delta===0?1: Math.min(6, Math.max(0.2, zoom*delta));
			const target = viewer.querySelector('img, iframe, embed, video, .text-preview, pre');
			if(target){
				target.classList.add('viewer-zoomable');
				target.style.transform = zoom===1? 'none' : 'scale('+zoom+')';
			}
			updateZoomLabel();
		}

		function toggleFullscreen(){
			viewer.classList.toggle('fullscreen');
			if(viewer.classList.contains('fullscreen')){
				document.body.style.overflow='hidden';
			}else{
				document.body.style.overflow='';
			}
		}

		function toggleWrap(){
			wrap = !wrap;
			if(textEl){
				textEl.classList.toggle('wrap', wrap);
				const code = textEl.querySelector('code');
				if(code) code.style.whiteSpace = wrap ? 'pre-wrap' : 'pre';
			}
		}

		function toggleLines(){
			showLines = !showLines;
			if(textEl){
				const pre = textEl.querySelector('pre');
				if(pre) {
					if(showLines) {
						pre.classList.add('line-numbers');
					} else {
						pre.classList.remove('line-numbers');
					}
					// Re-apply Prism line numbers if available
					if(typeof Prism !== 'undefined' && Prism.plugins.lineNumbers) {
						Prism.plugins.lineNumbers.resize(pre);
					}
				} else {
					// Fallback for plain text
					if(showLines){
						if(!textEl.dataset.lnApplied) applyLineNumbers(textEl);
						textEl.classList.add('with-lines');
					}else{
						textEl.classList.remove('with-lines');
					}
				}
			}
		}

		function copyText(){
			if(!textEl) return;
			const txt = textEl.dataset.original || textEl.innerText || '';
			navigator.clipboard.writeText(txt).then(()=>{
				const btn = actions.querySelector('[data-act="copy"]');
				if(btn){btn.classList.add('flash-copy'); setTimeout(()=>btn.classList.remove('flash-copy'), 900);} 
			}).catch(()=>{});
		}

		function cycleSpeed(){
			const media = viewer.querySelector('audio,video');
			if(!media) return;
			const speeds=[0.5,0.75,1,1.25,1.5,2];
			let idx = speeds.indexOf(media.playbackRate);
			idx = (idx+1) % speeds.length;
			media.playbackRate = speeds[idx];
			const btn = actions.querySelector('[data-act="speed"]');
			if(btn) btn.textContent=speeds[idx]+'x';
		}

		// Show buttons by kind
		if(['image','pdf','video','text','office'].includes(kind)){
			enable(actions.querySelector('[data-act="zoom-in"]'));
			enable(actions.querySelector('[data-act="zoom-out"]'));
			enable(actions.querySelector('[data-act="zoom-reset"]'));
		}
		if(kind==='text'){
			enable(actions.querySelector('[data-act="wrap"]'));
			enable(actions.querySelector('[data-act="lines"]'));
			enable(actions.querySelector('[data-act="copy"]'));
		}
		if(['audio','video'].includes(kind)){
			enable(actions.querySelector('[data-act="speed"]'));
		}

		actions.addEventListener('click', function(e){
			const btn = e.target.closest('[data-act]'); if(!btn) return;
			const act = btn.dataset.act;
			switch(act){
				case 'fullscreen': toggleFullscreen(); break;
				case 'zoom-in': applyZoom(1.1); break;
				case 'zoom-out': applyZoom(1/1.1); break;
				case 'zoom-reset': zoom=1; applyZoom(0); break; // delta 0 resets
				case 'wrap': toggleWrap(); break;
				case 'lines': toggleLines(); break;
				case 'copy': copyText(); break;
				case 'speed': cycleSpeed(); break;
			}
		});

		document.addEventListener('keydown', function(e){
			if(e.key==='f' && !e.metaKey && !e.ctrlKey){ toggleFullscreen(); e.preventDefault(); }
			if(e.ctrlKey){
				if(e.key==='+'|| e.key==='=' ){ applyZoom(1.1); e.preventDefault(); }
				if(e.key==='-' ){ applyZoom(1/1.1); e.preventDefault(); }
				if(e.key==='0' ){ zoom=1; applyZoom(0); e.preventDefault(); }
			}
		});
	});
})();
			idx = (idx+1) % speeds.length;
			media.playbackRate = speeds[idx];
			const btn = actions.querySelector('[data-act="speed"]');
			if(btn) btn.textContent=speeds[idx]+'x';
		}

		// Show buttons by kind
		if(['image','pdf','video','text','office'].includes(kind)){
			enable(actions.querySelector('[data-act="zoom-in"]'));
			enable(actions.querySelector('[data-act="zoom-out"]'));
			enable(actions.querySelector('[data-act="zoom-reset"]'));
		}
		if(kind==='text'){
			enable(actions.querySelector('[data-act="wrap"]'));
			enable(actions.querySelector('[data-act="lines"]'));
			enable(actions.querySelector('[data-act="copy"]'));
		}
		if(['audio','video'].includes(kind)){
			enable(actions.querySelector('[data-act="speed"]'));
		}

		actions.addEventListener('click', function(e){
			const btn = e.target.closest('[data-act]'); if(!btn) return;
			const act = btn.dataset.act;
			switch(act){
				case 'fullscreen': toggleFullscreen(); break;
				case 'zoom-in': applyZoom(1.1); break;
				case 'zoom-out': applyZoom(1/1.1); break;
				case 'zoom-reset': zoom=1; applyZoom(0); break; // delta 0 resets
				case 'wrap': toggleWrap(); break;
				case 'lines': toggleLines(); break;
				case 'copy': copyText(); break;
				case 'speed': cycleSpeed(); break;
			}
		});

		document.addEventListener('keydown', function(e){
			if(e.key==='f' && !e.metaKey && !e.ctrlKey){ toggleFullscreen(); e.preventDefault(); }
			if(e.ctrlKey){
				if(e.key==='+'|| e.key==='=' ){ applyZoom(1.1); e.preventDefault(); }
				if(e.key==='-' ){ applyZoom(1/1.1); e.preventDefault(); }
				if(e.key==='0' ){ zoom=1; applyZoom(0); e.preventDefault(); }
			}
		});
	});
})();
