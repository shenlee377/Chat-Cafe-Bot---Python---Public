// Keep page light for Discord embed; add simple toggle & utilities.
(function(){
	try{
		const pre = document.getElementById('json');
		const human = document.getElementById('human');
		const btnToggle = document.getElementById('toggle-json');
		const btnCopy = document.getElementById('copy-json');
		const btnDl = document.getElementById('download-json');

		// Toggle between human view and JSON
		if(btnToggle && pre && human){
			btnToggle.addEventListener('click', ()=>{
				const showingJson = !pre.hasAttribute('hidden');
				if(showingJson){
					// Hide JSON, show human view
					pre.setAttribute('hidden','');
					human.removeAttribute('hidden');
					btnToggle.setAttribute('aria-expanded','false');
					btnToggle.textContent = '切換 JSON 檢視';
				}else{
					// Show JSON, hide human view
					pre.removeAttribute('hidden');
					human.setAttribute('hidden','');
					btnToggle.setAttribute('aria-expanded','true');
					btnToggle.textContent = '返回可讀檢視';
				}
			});
		}

		// Copy JSON
		if(btnCopy && pre && navigator.clipboard){
			btnCopy.addEventListener('click', async ()=>{
				try{
					const txt = pre.textContent || '';
					await navigator.clipboard.writeText(txt);
					const old = btnCopy.textContent;
					btnCopy.textContent = '已複製 JSON';
					setTimeout(()=>btnCopy.textContent = old, 1200);
				}catch(e){ /* ignore */ }
			});
		}

		// Download JSON
		if(btnDl && pre){
			btnDl.addEventListener('click', ()=>{
				try{
					const content = pre.textContent || '';
					const blob = new Blob([content], {type:'application/json;charset=utf-8'});
					const url = URL.createObjectURL(blob);
					const a = document.createElement('a');
					a.href = url;
					a.download = 'tool_run.json';
					document.body.appendChild(a);
					a.click();
					a.remove();
					URL.revokeObjectURL(url);
				}catch(e){ /* ignore */ }
			});
		}
	}catch(e){ /* noop */ }
})();
