// error.js - 錯誤頁面互動腳本
// 功能:
// 1. 切換 Trace 顯示
// 2. Reload 按鈕
// 3. 鍵盤易用性 (Enter/Space)
// 4. 快速複製錯誤代碼 (雙擊錯誤代碼徽章)

document.addEventListener('DOMContentLoaded', () => {
	const traceToggle = document.getElementById('traceToggle');
	const trace = document.getElementById('trace');
	const reloadBtn = document.querySelector('[data-action="reload"]');
	const codeBadge = document.querySelector('.code-badge');

	if (traceToggle && trace) {
		const updateLabel = () => {
			traceToggle.textContent = trace.hidden ? '顯示詳細錯誤堆疊' : '隱藏詳細錯誤堆疊';
			traceToggle.setAttribute('aria-expanded', String(!trace.hidden));
		};
		traceToggle.addEventListener('click', () => {
			trace.hidden = !trace.hidden;
			if (!trace.hidden) {
				// 延後聚焦避免 layout 抖動
				setTimeout(() => trace.focus(), 30);
			}
			updateLabel();
		});
		updateLabel();
	}

	if (reloadBtn) {
		reloadBtn.addEventListener('click', () => location.reload());
	}

	if (codeBadge) {
		codeBadge.title = '雙擊以複製錯誤代碼';
		codeBadge.addEventListener('dblclick', () => {
			const text = codeBadge.textContent?.trim() || '';
			if (!text) return;
			navigator.clipboard?.writeText(text).then(() => {
				codeBadge.dataset.copied = 'true';
				codeBadge.classList.add('copied');
				setTimeout(() => {
					codeBadge.classList.remove('copied');
					delete codeBadge.dataset.copied;
				}, 1400);
			}).catch(() => {});
		});
	}
});
