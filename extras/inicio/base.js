const $=(i)=>document.getElementById(i),pb=window.phonebox,el=(t,c,x)=>{const n=document.createElement(t);if(c)n.className=c;if(x!=null)n.textContent=x;return n};
const OUT='cubic-bezier(.16,1,.3,1)',calm={os:matchMedia('(prefers-reduced-motion:reduce)'),own:false,get matches(){return this.own||this.os.matches}};
// Movimiento reducido: conserva los fundidos y quita desplazamientos, giros y desenfoques.
const move=(n,frames,o)=>{if(calm.matches)frames=frames.map((f)=>f.opacity==null?{}:{opacity:f.opacity});return n.animate(frames,{easing:OUT,duration:600,...o})};
// Lo que cambia de sitio se desliza desde donde estaba. Mide lo que se ve, así que un cambio a media animación no salta.
function slide(nodes,change,o={}){const at=new Map(nodes().map((n)=>[n.dataset.k,n.getBoundingClientRect()]));change();
 for(const n of nodes()){const a=at.get(n.dataset.k),b=n.getBoundingClientRect();if(!a){o.enter?.(n);continue}const x=a.left-b.left,y=a.top-b.top;
  if(Math.abs(x)+Math.abs(y)>1)move(n,[{transform:`translate(${x}px,${y}px)`},{transform:'none'}],{duration:o.duration||520})}}
let shown=true;const onShow=[];
new IntersectionObserver((e)=>{const v=e[e.length-1].isIntersecting;if(v===shown)return;shown=v;document.body.classList.toggle('still',!v);if(v)onShow.forEach((f)=>f());else if(picker)closePick(true)}).observe(document.documentElement);
// Tema: el puente manda las variables; se aplican a todas las páginas a la vez.
const onTheme=[];let fixed=null,themeKey='';
pb.on('push',(p)=>{const d=p&&p.ajustes&&p.ajustes.data;if(!d)return;const t=(d.temas||[]).find((x)=>x.id===d.tema)||{},k=JSON.stringify([t,d.calma]);if(k===themeKey)return;themeKey=k;
 calm.own=!!d.calma;document.documentElement.dataset.tema=t.id||'';document.body.classList.toggle('calm',calm.own);const s=document.documentElement.style;for(const n of[...s])if(n.startsWith('--')&&n!=='--h')s.removeProperty(n);
 for(const[n,v]of Object.entries(t.vars||{}))if(/^--[a-z0-9]+$/.test(n))s.setProperty(n,String(v));fixed=typeof t.matiz==='number'?t.matiz:null;onTheme.forEach((f)=>f())});
// Iconos y color de cada programa; uno desconocido recibe un color estable según su nombre.
const IC={Chrome:'<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.3"/><path d="M12 8.7h7.8M9.1 13.7 5.2 7M14.9 13.7 11 20.4"/>',Orca:'<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M7.5 10l2.5 2-2.5 2M12.5 14.5h4"/>',Spotify:'<circle cx="12" cy="12" r="8.5"/><path d="M7.5 9.700c3.200-.9 6.5-.6 9.300.9M8 12.700c2.700-.7 5.200-.4 7.600.8M8.5 15.5c2.100-.5 4-.3 5.900.7"/>',Beeper:'<path d="M20 11.5a7.5 7.5 0 0 1-11 6.600L4.5 19.5l1.400-4.300A7.5 7.5 0 1 1 20 11.5z"/>',Terminal:'<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M3.5 9h17M7 13l1.8 1.5L7 16"/>',Archivos:'<path d="M3.5 7.5v10a1.5 1.5 0 0 0 1.5 1.5h14a1.5 1.5 0 0 0 1.5-1.5V9.5A1.5 1.5 0 0 0 19 8h-7l-2-2.5H5A1.5 1.5 0 0 0 3.5 7z"/>'};
const svg=(p)=>{const s=document.createElementNS('http://www.w3.org/2000/svg','svg');s.setAttribute('viewBox','0 0 24 24');s.innerHTML=p;return s},icon=(a)=>svg(IC[a]||'<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M3.5 9h17"/>');
const KH={Chrome:75,Orca:32,Spotify:150,Beeper:240,Terminal:350,'Claude Code':320,PhoneBox:195,'Skills Manager':110,'Barra Island':285,Handy:175},hueOf=(a)=>KH[a]??[...a].reduce((h,c)=>(h*31+c.charCodeAt(0))%360,7);
const pushed=(key,f)=>{let k='';pb.on('push',(p)=>{const d=p&&p[key]&&p[key].data,j=JSON.stringify(d??null);if(j!==k){k=j;f(d)}})};
// Un botón que pide un segundo toque antes de hacer algo delicado.
function twice(b,ask,f){let t=0;const old=b.textContent;b.onclick=()=>{if(t){clearTimeout(t);t=0;b.textContent=old;return f()}b.textContent=ask;t=setTimeout(()=>{t=0;b.textContent=old},3000)}}
/* Navegación: el nombre vive abajo; tocar la franja abre el selector de vistas */
const ME='__ME__',NAMES={work:'Sesiones',system:'Sistema',ai:'Cuotas de IA',procs:'Procesos de PhoneBox',deck:'Atajos de PhoneBox',music:'Música',focus:'Concentración',world:'Mundo'};
const PI={home:'<path d="M4 11.5 12 4.5l8 7M6.5 9.8V19h11V9.8"/>',ventanas:'<rect x="3.5" y="5" width="11" height="9" rx="1.8"/><path d="M17.5 9.5h1a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H11a2 2 0 0 1-2-2"/>',atajos:'<rect x="4" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.8"/>',procesos:'<path d="M4.5 19V9M8.250 19V5M12 19v-7M15.750 19V8M19.5 19v-4"/>',claude:'<path d="M4.5 16.5a8.3 8.3 0 1 1 15 0M12 13.5l3.5-4.5"/>',ajustes:'<path d="M4 8h9M17.5 8H20M4 16h2.5M11 16h9"/><circle cx="15.2" cy="8" r="2.2"/><circle cx="8.8" cy="16" r="2.2"/>',work:'<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M7.5 10l2.5 2-2.5 2M12.5 14.5h4"/>',system:'<path d="M3.5 13h4l2.5-7 4 12 2.5-5h4"/>'};
let views=[{id:'home',n:'Inicio'},{id:'ventanas',n:'Ventanas'},{id:'atajos',n:'Atajos'},{id:'procesos',n:'Procesos'},{id:'claude',n:'Claude'},{id:'ajustes',n:'Ajustes'}],picker=null,tellT=0;
const nav=el('button'),navName=el('b'),navDots=el('span');nav.id='nav';nav.append(navName,navDots);document.body.append(nav);
const called=(v)=>NAMES[v.id]||v.n,here=()=>called(views.find((v)=>v.id===ME)||{n:''});
function label(t,bad){if(navName.textContent===t)return;const first=!navName.textContent;navName.textContent=t;navName.className=bad?'bad':'';if(!first)move(navName,[{opacity:0,transform:'translateY(.7rem)'},{opacity:1,transform:'none'}],{duration:420})}
// Un aviso ocupa el lugar del nombre unos segundos.
function tell(t,bad){label(t,bad);clearTimeout(tellT);tellT=setTimeout(()=>label(here()),6000)}
function drawNav(){label(here());nav.setAttribute('aria-label',here()+'. Elegir otra vista');navDots.replaceChildren(...views.map((v)=>el('i',v.id===ME?'on':'')))}
function closePick(now){const p=picker;if(!p)return;picker=null;nav.setAttribute('aria-expanded','false');if(now)return p.remove();move(p.firstChild,[{clipPath:'inset(0 0 0 0 round 2.6rem)',transform:'none'},{clipPath:'inset(82% 38% 0 38% round 2.6rem)',transform:'translateY(1.4rem)'}],{duration:260,fill:'forwards'});p.animate([{opacity:1},{opacity:0}],{duration:240,fill:'forwards'}).onfinish=()=>p.remove();nav.focus({preventScroll:true})}
function openPick(){if(picker)return;const p=picker=el('div'),box=el('div');p.id='pick';p.setAttribute('role','dialog');p.setAttribute('aria-modal','true');p.setAttribute('aria-label','Elegir vista');p.style.touchAction='none';
 const tiles=views.map((v)=>{const b=el('button','go2'+(v.id===ME?' on':''));if(v.id===ME)b.setAttribute('aria-current','page');b.append(svg(PI[v.id]||'<rect x="4" y="4" width="16" height="16" rx="3"/>'),el('b','cut',called(v)));
  b.onclick=(e)=>{if(v.id===ME)return closePick();const r=b.getBoundingClientRect();b.style.setProperty('--x',(e.clientX||r.left+r.width/2)-r.left+'px');b.style.setProperty('--y',(e.clientY||r.top+r.height/2)-r.top+'px');tiles.forEach((t)=>t.classList.toggle('on',t===b));setTimeout(()=>{pb.goto(v.id);setTimeout(()=>closePick(true),700)},170)};return b});
 box.append(...tiles);p.append(box);p.onclick=(e)=>{if(e.target===p||e.target===box)closePick()};p.onkeydown=(e)=>{if(e.key==='Escape')closePick();if(e.key==='Tab'){const i=tiles.indexOf(document.activeElement);e.preventDefault();tiles[(i+(e.shiftKey?-1:1)+tiles.length)%tiles.length].focus()}};
 let y0=null;p.onpointerdown=(e)=>y0=e.clientY;p.onpointerup=(e)=>{if(y0!=null&&e.clientY-y0>50)closePick();y0=null};
 document.body.append(p);nav.setAttribute('aria-expanded','true');p.animate([{opacity:0},{opacity:1}],{duration:260});
 move(box,[{clipPath:'inset(82% 38% 0 38% round 2.6rem)',transform:'translateY(1.4rem)'},{clipPath:'inset(0 0 0 0 round 2.6rem)',transform:'none'}],{duration:560});
 tiles.forEach((t,i)=>move(t,[{opacity:0,transform:'translateY(1.6rem) scale(.94)'},{opacity:1,transform:'none'}],{delay:50+i*24,duration:480,fill:'backwards'}));(tiles.find((t)=>t.classList.contains('on'))||tiles[0]).focus({preventScroll:true})}
nav.setAttribute('aria-haspopup','dialog');nav.onclick=openPick;drawNav();
pushed('paginas',(d)=>{if(Array.isArray(d)&&d.length){views=d;drawNav();if(picker)closePick(true)}});
