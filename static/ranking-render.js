"use strict";
(() => {
let songs=[],intro=0,outro=0,total=0,title="",subtitle="",cta="",spectrum=[],frameImage=null;
const visualMap=new Map(),canvas=document.getElementById("stage"),ctx=canvas.getContext("2d"),W=540,H=960;
ctx.scale(2,2);
function wrap(str,max){const words=str.split(/\s+/),lines=[];let cur="";for(const word of words){const test=cur?cur+" "+word:word;if(ctx.measureText(test).width>max&&cur){lines.push(cur);cur=word}else cur=test}if(cur)lines.push(cur);return lines;}
function shortText(str,max,size,space){font(size,700);let r=String(str);if(ctx.measureText(r).width+space*r.length<=max)return r;while(r.length>1&&ctx.measureText(r+"…").width+space*r.length>max)r=r.slice(0,-1);return r+"…"}
function centerTitle(str,x,y,size,w,maxLines,color="#fff"){let lines;for(;size>=16;size--){font(size,700);lines=wrap(String(str).toUpperCase(),w);if(lines.length<=maxLines&&lines.every(l=>ctx.measureText(l).width<=w))break}lines=lines.slice(0,maxLines);for(let i=0;i<lines.length;i++)text(shortText(lines[i],w,size,0),x,y+i*(size+4),size,color,900,"center")}
function image(src){return new Promise((resolve,reject)=>{if(!src){resolve(null);return}const im=new Image();im.onload=()=>resolve(im);im.onerror=()=>reject(Error("Imagem inválida"));im.src=src;})}
const clamp=(v,l=0,h=1)=>Math.max(l,Math.min(h,v)),ease=x=>1-Math.pow(1-clamp(x),3),mix=(a,b,x)=>a+(b-a)*x,rad=Math.PI/180;
function rgba(hex,a){const v=parseInt(hex.slice(1),16);return 'rgba('+((v>>16)&255)+','+((v>>8)&255)+','+(v&255)+','+a+')'}
function linear(x1,y1,x2,y2,stops){const g=ctx.createLinearGradient(x1,y1,x2,y2);stops.forEach(([p,c])=>g.addColorStop(p,c));return g}
function radial(x,y,r,stops){const g=ctx.createRadialGradient(x,y,0,x,y,r);stops.forEach(([p,c])=>g.addColorStop(p,c));return g}
function font(size,weight=800){ctx.font='700 '+size+'px Countdown, Arial, sans-serif'}
function text(str,x,y,size,color='#fff',weight=800,align='left'){font(size,weight);ctx.fillStyle=color;ctx.textAlign=align;ctx.textBaseline='alphabetic';ctx.fillText(str,x,y)}
function spaced(str,x,y,size,color,space=2,align='left'){font(size,700);const chars=[...str];const width=chars.reduce((s,c)=>s+ctx.measureText(c).width,0)+(chars.length-1)*space;let pos=align==='center'?x-width/2:align==='right'?x-width:x;ctx.fillStyle=color;ctx.textAlign='left';let xx=pos;for(const c of chars){ctx.fillText(c,xx,y);xx+=ctx.measureText(c).width+space}}
function rr(x,y,w,h,r){ctx.beginPath();ctx.roundRect(x,y,w,h,r);}
function ellipse(x,y,rx,ry,angle,fill,stroke,width=1){ctx.beginPath();ctx.ellipse(x,y,rx,ry,angle,0,Math.PI*2);if(fill){ctx.fillStyle=fill;ctx.fill()}if(stroke){ctx.lineWidth=width;ctx.strokeStyle=stroke;ctx.stroke()}}
function line(x1,y1,x2,y2,color,width=1){ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke()}
function star(x,y,r,points,spin,color){ctx.beginPath();for(let i=0;i<points*2;i++){const a=spin+i*Math.PI/points,rrr=i%2===0?r:r*.23;const xx=x+Math.cos(a)*rrr,yy=y+Math.sin(a)*rrr;i?ctx.lineTo(xx,yy):ctx.moveTo(xx,yy)}ctx.closePath();ctx.fillStyle=color;ctx.fill()}
function stageAt(v){if(v<intro)return{idx:-1,s:songs[0],local:v,dur:intro};const i=songs.findIndex(s=>v<s.start+s.duration);if(i>=0)return{idx:i,s:songs[i],local:v-songs[i].start,dur:songs[i].duration};return{idx:songs.length,s:songs[songs.length-1],local:v-(total-outro),dur:outro}}
function rhythm(v,idx){return .5+.5*Math.sin(v*Math.PI*4.3+idx*.82)}
function background(s,v,beat,idx){ctx.fillStyle=linear(0,0,W,H,[[0,'#080814'],[.48,'#110b23'],[1,'#060611']]);ctx.fillRect(0,0,W,H);
 const x=135+100*Math.sin(v*.58+idx),y=340+110*Math.cos(v*.49);ctx.fillStyle=radial(x,y,400,[[0,rgba(s.b,.65)],[.5,rgba(s.b,.14)],[1,rgba(s.b,0)]]);ctx.fillRect(0,0,W,H);
 ctx.fillStyle=radial(450,730+70*Math.cos(v*.63),410,[[0,rgba(s.a,.33)],[.47,rgba(s.a,.1)],[1,rgba(s.a,0)]]);ctx.fillRect(0,0,W,H);
 ctx.save();ctx.globalAlpha=.14;for(let j=0;j<16;j++){let xx=-320+j*80;const shift=22*Math.sin(v*.5);line(270+shift,535,xx,990,'#b2b5ec',.8)}for(let j=0;j<15;j++){let yy=535+(j/14)**2*425;line(0,yy,W,yy,'#ac99ff',.8)}ctx.restore();
 for(let j=0;j<47;j++){const px=(j*137.508+v*(4+(j%6)))%W,py=(j*91.36+Math.sin(v*.6+j)*19+1000)%H;const alpha=.12+.18*(.5+.5*Math.sin(j*2+v*2));ctx.fillStyle=rgba(j%2?s.c:s.a,alpha);ctx.fillRect(px,py,j%7?1.3:3, j%7?1.3:3)}
 ctx.save();ctx.translate(W*.5,H*.43);ctx.rotate(-.56+Math.sin(v*.15)*.05);for(let j=0;j<5;j++){ctx.strokeStyle=rgba(s.c,.08+j*.012);ctx.lineWidth=1;ctx.strokeRect(-395-j*18,-150-j*19,790+j*36,300+j*38)}ctx.restore();
 ctx.fillStyle=linear(0,0,0,H,[[0,'#04040a70'],[.2,'#00000000'],[.68,'#00000000'],[1,'#03030cbb']]);ctx.fillRect(0,0,W,H);
}
function header(idx,s){spaced('ALÉM DA LETRA',32,49,15,'#ffffff',2.6);spaced(shortText(subtitle,260,13,1.1),508,49,13,'#ffffffac',1.1,'right');line(32,64,508,64,'#ffffff35');for(let i=0;i<songs.length;i++){const step=480/songs.length,x=32+i*step;const c=i<idx?s.a:i===idx?'#fff':'#ffffff29';rr(x,80,Math.max(2,step-5),4,2);ctx.fillStyle=c;ctx.fill()}spaced('TOP '+songs.length,32,124,17,'#ffffffaa',2);spaced(idx>=0&&idx<songs.length?'#'+String(s.rank).padStart(2,'0'):'COUNTDOWN',508,idx>=0&&idx<songs.length?144:124,idx>=0&&idx<songs.length?38:15,s.c,1.3,'right')}
function imageReady(im){return !!im&&(im.videoWidth||im.naturalWidth||im.width)>0&&(im.videoHeight||im.naturalHeight||im.height)>0&&(!('readyState' in im)||im.readyState>=2)}
function coverCrop(im,x,y,w,h,zoom=1,dx=0,dy=0){if(!imageReady(im))return false;const iw=im.videoWidth||im.naturalWidth||im.width,ih=im.videoHeight||im.naturalHeight||im.height;const sc=Math.max(w/iw,h/ih)*zoom,dw=iw*sc,dh=ih*sc;ctx.drawImage(im,x+(w-dw)/2+dx,y+(h-dh)/2+dy,dw,dh);return true}
function coverFor(s){const i=songs.length-s.rank;return visualMap.get(i)?.cover||null}
function posterFor(s){const i=songs.length-s.rank;return visualMap.get(i)?.poster||visualMap.get(i)?.cover||null}
function drawDiscCover(s,v){const im=coverFor(s);if(!imageReady(im))return;ctx.save();ctx.beginPath();ctx.arc(0,0,110,0,Math.PI*2);ctx.clip();ctx.rotate(v*1.05);coverCrop(im,-111,-111,222,222,1.03);ctx.restore();ellipse(0,0,109,109,0,radial(-30,-30,158,[[0,'#ffffff17'],[.6,'#11111a08'],[1,'#06061177']]),'#ffffff66',1.25)}
function videoFrame(s,v,local,amount){if(amount<=0)return;const i=songs.length-s.rank,e=visualMap.get(i),vw=476,vh=268,x=32,y=322;ctx.save();ctx.globalAlpha=amount;const p=ease(amount),scale=.92+.08*p;ctx.translate(270,y+vh/2+12*(1-p));ctx.scale(scale,scale);ctx.translate(-270,-y-vh/2);ctx.shadowColor=rgba(s.a,.54);ctx.shadowBlur=20;rr(x,y,vw,vh,15);ctx.fillStyle='#0b0d15';ctx.fill();ctx.shadowBlur=0;ctx.save();rr(x,y,vw,vh,15);ctx.clip();let video=frameImage,realClip=imageReady(video);let im=realClip?video:posterFor(s);if(!coverCrop(im,x,y,vw,vh,realClip?1:1.065+.03*Math.sin(local*.4),realClip?0:6*Math.sin(local*.5),realClip?0:4*Math.cos(local*.7))){ctx.fillStyle=linear(x,y,x+vw,y+vh,[[0,s.b],[1,s.a]]);ctx.fillRect(x,y,vw,vh);ctx.save();ctx.translate(x+vw/2,y+vh/2);for(let j=0;j<9;j++)ellipse(0,0,120+j*6,45+j*6,v*.3+j*.25,null,rgba(s.c,.28),1.2);centerTitle(s.title,0,0,42,420,2);ctx.restore()}
if(!realClip){ctx.fillStyle=linear(x,y,x+vw,y+vh,[[0,'#00000012'],[.55,'#00000000'],[1,rgba(s.a,.19)]]);ctx.fillRect(x,y,vw,vh);const sweep=(local*55)%(vw+140)-70;ctx.fillStyle=radial(x+sweep,y+vh*.15,105,[[0,rgba(s.c,.11)],[1,'#ffffff00']]);ctx.fillRect(x,y,vw,vh)}
ctx.restore();rr(x,y,vw,vh,15);ctx.strokeStyle='#ffffffe0';ctx.lineWidth=1.3;ctx.stroke();rr(x+4,y+4,vw-8,vh-8,11);ctx.strokeStyle=rgba(s.c,.25);ctx.lineWidth=1;ctx.stroke();

ctx.restore()}
function wireFrame(s,v,cx,cy,r){ctx.save();ctx.translate(cx,cy);ctx.rotate(v*.32);for(let j=0;j<3;j++)ellipse(0,0,r+10*j,r*.32+3*j, j*Math.PI/3+.12,null,rgba(s.c,.55-j*.13),1.3);ctx.restore()}
function art(s,v,beat,compact=0){const X=270,Y=411,R=151,move=Math.sin(v*.7)*7;ctx.save();ctx.translate(X,Y+move);ctx.rotate(-.07+Math.sin(v*.55)*.035);const originalAlpha=ctx.globalAlpha;ctx.globalAlpha=originalAlpha*mix(1,.23,compact);ctx.shadowColor=rgba(s.a,.65);ctx.shadowBlur=32+beat*15;rr(-166,-166,332,332,20);ctx.fillStyle='#0b0c18';ctx.fill();ctx.shadowBlur=0;ctx.save();rr(-166,-166,332,332,20);ctx.clip();
 ctx.fillStyle=linear(-166,-166,166,166,[[0,s.b],[.5,'#11112a'],[1,s.a]]);ctx.fillRect(-170,-170,340,340);
 ctx.save();ctx.rotate(-.28);for(let i=-6;i<7;i++){const x=i*47;line(x,-260,x,260,rgba(s.c,.13),1)}for(let i=-6;i<7;i++)line(-260,i*47,260,i*47,rgba(s.c,.13),1);ctx.restore();
 const g=radial(15,-30,168,[[0,rgba(s.c,.65)],[.35,rgba(s.a,.24)],[1,rgba(s.b,0)]]);ctx.fillStyle=g;ctx.fillRect(-166,-166,332,332);ctx.globalAlpha=originalAlpha;
 ctx.save();ctx.translate(0,0);const sc=1+beat*.025;ctx.scale(sc,sc);
 // Stylized chrome record, original art; each track uses a different orbit geometry.
 const disc=ctx.createConicGradient(v*.25,0,0);[[0,'#101525'],[.12,s.c],[.22,'#37394f'],[.38,s.a],[.52,'#0e1020'],[.63,'#e8edff'],[.82,s.b],[1,'#101525']].forEach(x=>disc.addColorStop(...x));
 ellipse(0,0,114,114,0,disc,'#ffffff88',1.4);drawDiscCover(s,v);
 for(let i=0;i<16;i++){const rr=35+i*5;ellipse(0,0,rr,rr,0,null,i%3?'#080a2239':'#ffffff40',.9)}
 ellipse(0,0,42,42,0,linear(-40,-40,45,50,[[0,'#ffffff'],[.46,s.a],[1,s.b]]),'#ffffffaa',1.4);
 ellipse(0,0,6,6,0,'#101018','#ffffffa0',1);
 if(s.motif===0){for(let i=0;i<5;i++){let a=v*.6+i*2*Math.PI/5;star(Math.cos(a)*127,Math.sin(a)*127,14+beat*7,4,a,s.c)}}
 if(s.motif===1){ctx.save();ctx.rotate(v*.35);for(let i=0;i<6;i++){ctx.rotate(Math.PI/3);line(0,116,0,149,rgba(s.c,.9),3);ellipse(0,145,3,3,0,s.c)}ctx.restore()}
 if(s.motif===2){for(let j=0;j<3;j++)ellipse(0,0,137,54+j*18,v*.5+j*.62,null,rgba(s.c,.6),1.4)}
 if(s.motif===3){for(let i=0;i<4;i++){let a=v*.35+i*Math.PI/2;star(Math.cos(a)*130,Math.sin(a)*130,20+beat*6,4,a,s.c)}}
 if(s.motif===4){ctx.save();ctx.rotate(-v*.45);for(let j=0;j<12;j++){ctx.rotate(Math.PI/6);line(132,0,146,0,s.c,j%3?1:4)}ctx.restore()}
 ctx.restore();ctx.restore();ctx.globalAlpha=originalAlpha*mix(1,.23,compact);
 rr(-166,-166,332,332,20);ctx.strokeStyle='#ffffff96';ctx.lineWidth=1.4;ctx.stroke();rr(-155,-155,310,310,14);ctx.strokeStyle='#ffffff44';ctx.lineWidth=1;ctx.stroke();
 ctx.restore();ctx.save();ctx.globalAlpha*=mix(1,.54,compact);wireFrame(s,v,X,Y+move,197);
 star(82,237,17+beat*5,4,0,s.c);star(463,556,23+beat*8,4,0,s.c);ctx.restore();
}
function drawTitle(s,local){const p=ease((local-.16)/.38);ctx.save();ctx.globalAlpha=p;ctx.translate(0,18*(1-p));spaced(String(s.year),32,624,15,s.c,2.4);
 let size=s.title.length>24?45:s.title.length>16?50:64,lines=[]; for(;size>=20;size--){font(size,900);lines=wrap(s.title.toUpperCase(),474);if(lines.length<=2&&lines.every(l=>ctx.measureText(l).width<=474))break;} if(lines.length>2)lines=lines.slice(0,2);
 const lineHeight=size*.91,startY=642+size;for(let i=0;i<lines.length;i++)text(lines[i],32,startY+i*lineHeight,size,'#ffffff',900);
 const artistY=Math.min(791,startY+(lines.length-1)*lineHeight+36);let artistSize=24; font(artistSize,700);while(ctx.measureText(s.artist.toUpperCase()).width>474&&artistSize>16){artistSize--;font(artistSize,700)}text(shortText(s.artist.toUpperCase(),474,artistSize,0),32,artistY,artistSize,'#e8e7f2',700);ctx.restore();}
function waveform(v,s,beat){const n=50,baseY=848,width=477/n;let real=Array.isArray(spectrum)&&spectrum.length>0;
 for(let i=0;i<n;i++){let f=real?spectrum[Math.min(spectrum.length-1,Math.floor(i*spectrum.length/n))]:Math.abs(Math.sin(i*.79+v*9)*Math.cos(i*.14-v*4.8))*.72+beat*.18+.045;let h=4+clamp(f)*43;ctx.fillStyle=linear(0,baseY-h,0,baseY+h,[[0,s.c],[.45,s.a],[1,rgba(s.b,.65)]]);rr(32+i*width,baseY-h,width-3,h*2,3);ctx.fill()}
}
function format(sec){const x=Math.floor(Math.max(sec,0));return Math.floor(x/60)+':'+String(x%60).padStart(2,'0')}
function footer(s,local,dur,v){const y=917,w=476;rr(32,y,w,4,2);ctx.fillStyle='#ffffff29';ctx.fill();rr(32,y,Math.max(1,w*clamp(local/dur)),4,2);ctx.fillStyle=s.a;ctx.fill();spaced(format(v),32,943,11,'#ffffffa0',1);spaced('ALÉM DA LETRA',508,943,11,'#ffffffa0',1,'right')}
function transition(s,local,dur){const tr=.34;let a=local<tr?Math.pow(1-local/tr,2):local>dur-.2?Math.pow((local-dur+.2)/.2,2):0;if(a<=0)return;ctx.save();ctx.globalAlpha=a*.83;ctx.translate(270,480);ctx.rotate(-.32);const slide=local<tr?mix(0,940,clamp(local/tr)):mix(-940,0,clamp((local-(dur-.2))/.2));ctx.translate(slide,0);ctx.fillStyle=linear(-310,0,310,0,[[0,'#070911'],[.45,s.b],[.77,s.a],[1,'#070911']]);ctx.fillRect(-380,-730,760,1460);ctx.restore()}
function splash(v,local,dur,s,isOutro){const p=ease(local/.7);header(isOutro?songs.length:-1,s);ctx.save();ctx.translate(270,425);ctx.scale(.94+.06*p,.94+.06*p);ctx.globalAlpha=p;wireFrame(s,v,0,0,205);ellipse(0,0,178,178,0,null,rgba(s.a,.45),1);ellipse(0,0,185,185,0,null,rgba(s.c,.25),1);
 if(!isOutro){spaced('O MELHOR DA MÚSICA',0,-141,17,s.c,4,'center');text('TOP',0,-8,126,'#fff',900,'center');text(String(songs.length).padStart(2,'0'),0,125,155,s.a,900,'center');}else{spaced('E PRA VOCÊ?',0,-150,20,s.c,3,'center');centerTitle(cta,0,-24,62,450,3,s.a);spaced('COMENTA AÍ',0,158,21,'#fff',3,'center')}
 ctx.restore();if(!isOutro){centerTitle(title.replace(/^Top\s+\d+\s*/i,'' )||title,270,685,49,468,3);spaced(shortText(subtitle,440,14,2),270,834,14,s.c,2,'center')}else{spaced('ALÉM DA LETRA',270,760,20,'#fff',4,'center')}
 footer(s,local,dur,v)}
function render(v){v=clamp(v,0,total-.0001);const {idx,s,local,dur}=stageAt(v),beat=rhythm(v,idx);background(s,v,beat,idx);if(idx<0||idx===songs.length){splash(v,local,dur,s,idx===songs.length)}else{header(idx,s);ctx.save();ctx.globalAlpha=.13;ctx.textAlign='center';font(282,900);ctx.fillStyle=s.c;ctx.fillText(String(s.rank).padStart(2,'0'),270,363);ctx.restore();const r=ease(local/.16),travel=clamp((local-.28)/.5),shift=travel*travel*(3-2*travel),artScale=mix(.91+.09*r,.46,shift),artY=mix(411,228,shift);videoFrame(s,v,local,ease((local-.37)/.40));ctx.save();ctx.translate(270,artY);ctx.scale(artScale,artScale);ctx.translate(-270,-411);ctx.globalAlpha=r;art(s,v,beat,shift);ctx.restore();drawTitle(s,local);waveform(v,s,beat);footer(s,local,dur,v);if(s.rank===1&&local>.82){spaced('PRIMEIRO LUGAR',270,146,11,s.c,1.8,'center')}}transition(s,local,dur);return idx}

window.RankingCinema={
 async mount(model){await document.fonts.load('700 30px Countdown');await document.fonts.ready;title=model.title;subtitle=model.subtitle;cta=model.cta;intro=model.intro_seconds;outro=model.outro_seconds;let cursor=intro;visualMap.clear();songs=model.tracks.map((r,i)=>{let x={...r,start:cursor,a:r.colors[0],b:r.colors[1],c:r.colors[2],motif:i%5};cursor+=r.duration;return x});total=cursor+outro;
 await Promise.all(model.tracks.map(async(r,i)=>visualMap.set(i,{cover:await image(r.cover),poster:await image(r.poster)})));},
 async seek(t,frame,spec){frameImage=await image(frame);spectrum=spec||[];render(t);return canvas.toDataURL("image/jpeg",.92).split(",")[1]}
};
})();
