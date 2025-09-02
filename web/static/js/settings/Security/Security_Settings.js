document.addEventListener('DOMContentLoaded',()=>{
	if(location.hash){
		const el=document.querySelector(location.hash);
		if(el) el.scrollIntoView({behavior:'smooth'});
	}
});
