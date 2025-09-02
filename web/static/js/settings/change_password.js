// change_password.html 專用 JS

document.addEventListener('DOMContentLoaded', ()=>{
 const passwordInput=document.getElementById('new_password');
 const confirmPasswordInput=document.getElementById('confirm_password');
 const passwordStrengthBar=document.getElementById('passwordStrengthBar');
 const passwordHint=document.getElementById('passwordHint');
 passwordInput.addEventListener('input',function(){
   const p=this.value;let s=0;let hint='';
   if(p.length>=8)s+=25; if(/[A-Z]/.test(p))s+=25; if(/[0-9]/.test(p))s+=25; if(/[^A-Za-z0-9]/.test(p))s+=25;
   passwordStrengthBar.style.width=s+'%';
   if(s<=25){passwordStrengthBar.style.backgroundColor='#dc3545';hint='很弱：至少8個字符，包含大寫字母，數字和特殊符號';}
   else if(s<=50){passwordStrengthBar.style.backgroundColor='#ffc107';hint='一般：嘗試增加大寫字母，數字或特殊符號';}
   else if(s<=75){passwordStrengthBar.style.backgroundColor='#17a2b8';hint='強：再增加一種字符類型以獲得最佳安全性';}
   else{passwordStrengthBar.style.backgroundColor='#28a745';hint='非常強：密碼安全！';}
   passwordHint.textContent='密碼強度: '+hint;});
 function checkMatch(){if(confirmPasswordInput.value===''){confirmPasswordInput.style.borderColor='';return;} if(passwordInput.value===confirmPasswordInput.value){confirmPasswordInput.style.borderColor='#28a745';} else {confirmPasswordInput.style.borderColor='#dc3545';}}
 passwordInput.addEventListener('input',checkMatch);confirmPasswordInput.addEventListener('input',checkMatch);
 document.querySelector('form').addEventListener('submit',function(e){if(passwordInput.value!==confirmPasswordInput.value){e.preventDefault();passwordHint.textContent='錯誤：兩次輸入的密碼不匹配！';passwordHint.style.color='#dc3545';}});
});
