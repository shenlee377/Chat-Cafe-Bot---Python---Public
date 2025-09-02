function setAmount(v){document.getElementById('amount').value=v;}
function validateAmount(){
  const v=parseInt(document.getElementById('amount').value||'0',10);
  if(!v||v<=0){alert('請輸入有效金額');return false;}
  return true;
}
