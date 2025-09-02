// pay_status.html 專用 JS
// 用於模擬付款頁面倒數與進度條
function simulateRedirect(orderNo, callbackUrl) {
  let n = 2;
  const countEl = document.getElementById('count');
  const barEl = document.getElementById('bar');
  if (!countEl || !barEl) return;
  const t = setInterval(() => {
    n--;
    countEl.innerText = n;
    barEl.style.width = ((2 - n) / 2 * 100) + '%';
    if (n <= 0) {
      clearInterval(t);
      window.location.href = callbackUrl + '?order_no=' + orderNo + '&status=success';
    }
  }, 1000);
}
// 若頁面有 stage==redirect，則自動啟動
if (document.getElementById('count') && document.getElementById('bar')) {
  // 需由 Jinja2 注入 order_no 與 callbackUrl
  const orderNo = window.PAY_STATUS_ORDER_NO || '';
  const callbackUrl = window.PAY_STATUS_CALLBACK_URL || '';
  if (orderNo && callbackUrl) {
    simulateRedirect(orderNo, callbackUrl);
  }
}
