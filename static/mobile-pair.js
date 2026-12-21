"use strict";
(() => {
  const v=id=>document.getElementById(id);
  const code=new URLSearchParams(location.hash.slice(1)).get("code");
  if(code){v("pairCode").value=code;history.replaceState(null,"",location.pathname);}
  v("pairLabel").value=/iPhone/i.test(navigator.userAgent)?"iPhone":/Android/i.test(navigator.userAgent)?"Android":"Meu dispositivo";
  if("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(()=>{});
  v("pairForm").addEventListener("submit",async e=>{
    e.preventDefault();v("pairSubmit").disabled=true;v("pairError").textContent="";
    try{
      const response=await fetch("/api/mobile/pair",{method:"POST",headers:{"Content-Type":"application/json","X-Studio-Client":"local"},body:JSON.stringify({code:v("pairCode").value.trim(),label:v("pairLabel").value.trim()})});
      const result=await response.json();
      if(!response.ok)throw new Error(typeof result.detail==="string"?result.detail:"Confira o código de pareamento.");
      location.replace("/");
    }catch(error){v("pairError").textContent=error.message||"Não foi possível acessar seu PC.";v("pairSubmit").disabled=false;}
  });
})();
