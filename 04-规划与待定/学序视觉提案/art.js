'use strict';
// Original vector illustrations. All random-looking details share fixed seeds.
const repeat=(n,paint)=>Array.from({length:n},(_,i)=>paint(i)).join('');
function seed(n){return ()=> ((n=Math.imul(n,1664525)+1013904223>>>0)/4294967296)}
function daytime(){
  const cloud=(x,y,s)=>`<g transform="translate(${x} ${y}) scale(${s})"><path fill="#fff" d="M-80 0q2-20 22-17Q-51-38-30-32C-24-82 35-60 36-28Q59-33 63-13Q82-14 90 0Z"/></g>`;
  const windows=(x,y,n)=>repeat(n,i=>`<g transform="translate(${x+20*i} ${y})"><path fill="#5d819d" d="M0 19V5a5 5 0 0110 0v14"/><path d="M5 0v19M0 7h10" stroke="#d6f0ff" stroke-width="1.5"/><path stroke="#fffdf6" stroke-width="3" d="M-2 20h14"/></g>`);
  const pine=(x,y,s,p)=>`<g transform="translate(${x} ${y}) scale(${s})"><path fill="#926548" d="M-2-40h4V0h-4z"/><path fill="${p}" d="M0-99C-8-99-19-36-15-22Q-10-7 0-7Q20-8 15-36Q8-97 0-99"/><path opacity=".15" fill="#064650" d="M0-99q22 51 14 80Q11-7 0-7z"/></g>`;
  const hall=x=>`<g transform="translate(${x} 146)">
  <path fill="#fbdeb4" d="M0 14h151v93H0z"/><path d="M-12 18 11-15h122l28 33Z" fill="#fb7852"/><path fill="#d55142" d="m133-15 27 33h-28l-7-33"/>
  <path stroke="#fffaf0" stroke-width="5" d="M-7 19h166M-2 58h153M-3 101h154"/>
  ${windows(10,29,7)}${windows(10,69,7)}
  <path fill="#fffff6" d="M22-19h11v18H22zm77 0h11v18H99z"/></g>`;
  return `<svg class="summer" preserveAspectRatio="xMaxYMax meet" viewBox="0 0 840 290" aria-hidden="true">
    <defs>
      <linearGradient id="land" x2="0" y2="1"><stop stop-color="#a6d958"/><stop offset="1" stop-color="#349f79"/></linearGradient>
      <linearGradient id="peach"><stop stop-color="#ff9966"/><stop offset="1" stop-color="#fa654c"/></linearGradient>
      <linearGradient id="hill"><stop stop-color="#86cae5" stop-opacity="0"/><stop offset=".55" stop-color="#8bcdec"/></linearGradient>
    </defs>
    <circle cx="653" cy="118" r="89" fill="#fff" opacity=".25"/><circle cx="653" cy="118" r="77" fill="#fff4ad"/>
    <g class="clouds" opacity=".92">${cloud(206,100,.62)}${cloud(727,86,.73)}${cloud(326,51,.32)}${cloud(491,119,1.28)}${cloud(825,170,1.13)}</g>
    <path fill="url(#hill)" d="M0 240Q230 140 320 190Q420 120 510 180Q630 166 684 188Q762 126 840 139V265H0Z"/>
    <path fill="#5bb7a5" d="M163 264Q330 150 421 206Q630 228 745 185T863 194V268Z"/>
    <path fill="#49a291" d="M218 262Q290 201 464 213L840 182V271Z"/>
    ${pine(352,257,.76,'#227978')}${pine(373,256,1.17,'#2e9181')}${pine(693,250,1,'#438d76')}
    ${hall(395)}${hall(565)}
    <g transform="translate(515 0)">
    <path fill="#fff5d7" d="M3 247V93H83V247Z"/><path fill="#e5bb8c" d="M68 93H83V247H68z"/>
    <path fill="#fffdfa" d="M0 93h86v9H0zM0 150h86v8H0Z"/>
    <path fill="#dd5137" d="M-5 94 40 35 86 94Z"/><path fill="#ff8760" d="M-5 94 40 35 64 94Z"/>
    <path d="M40 40V6" stroke="#315779" stroke-width="2"/><path fill="#f75e47" d="M41 7q13-5 27 3l-8 4 6 5q-15-2-25 2z"/>
    <circle cx="36" cy="125" r="20" stroke="#e0ae68" stroke-width="3" fill="#fff"/>
    <g stroke="#204866" stroke-width="2" stroke-linecap="round"><path d="M36 112V125L46 130"/>${repeat(12,i=>`<path transform="rotate(${30*i} 36 125)" d="M36 109v1"/>`)}</g>
    <path fill="#1e4563" d="M21 248v-32a20 20 0 0140 0v32"/><path stroke="#e9af80" stroke-width="3" d="M41 212v36"/>
    <path stroke="#fff" stroke-width="7" d="M8 193v54m66-54v54"/><path fill="#f0644a" d="M-15 191 40 157 98 191Z"/>
    <path fill="#fffdf7" d="M-16 190h116v7H-16zM2 190 40 168 81 190Z"/><circle fill="#ebb06a" cx="40" cy="181" r="5"/>
    </g>
    ${pine(474,246,.78,'#42885a')}${pine(450,250,.61,'#7fb94a')}${pine(640,249,.94,'#348565')}${pine(659,248,.71,'#79af4d')}
    <path fill="url(#land)" d="M79 290Q234 251 410 247L570 245Q745 237 840 204V290Z"/>
    <path fill="#ffefc9" d="M526 246H578Q595 252 569 263T600 291H466Q430 274 515 263T526 246"/>
    <path d="M154 290Q270 261 406 268T648 290" fill="#bfe35e"/>
    <path d="M583 290Q750 230 840 245V293" fill="#138782"/>
    ${repeat(9,i=>pine(685+i*22,247-i*2,.71+(i*37%73)/70,['#26666b','#48966d','#6fae4e'][i%3]))}
    <g fill="#28856e">${repeat(8,i=>`<circle cx="${290+19*i}" cy="${274-i*2}" r="${12+i*3%10}"/>`)}</g>
    <path d="M68 242C205 190 300 217 310 147C318 91 248 101 264 151S364 127 402 92" stroke="white" stroke-width="2.2" stroke-dasharray="5 7" fill="none"/>
    <g class="fly"><path fill="white" d="M360 89 437 60 405 115 392 96 376 100Z"/><path fill="#70aadc" d="M376 100 437 60 392 96 390 107Z"/><path fill="#235986" d="M390 107 392 96 398 104Z"/></g>
    <g class="balloon"><path d="m770 83 6 15h10l7-15" stroke="#946036" stroke-width="1.6" fill="none"/>
    <path fill="#fff3ce" d="M776 90q-29-28-26-43a31 31 0 0162 0q3 15-26 43z"/>
    <path fill="url(#peach)" d="M781 16c-55 9-10 71-5 74q-29-28-26-43a31 31 0 0162 0q3 15-26 43c6-9 47-66-5-74M779 90C757 33 779 16 781 16c3 0 24 17 2 74Z"/>
    <path fill="#ae6843" d="M775 97h12l-1 9h-10z"/></g>
    <path d="M320 72q7 0 11 5 1-6 10-10m-49 21q6-1 9 3 3-6 7-7m350-43q6-1 10 3 2-6 9-8" fill="none" stroke="#27628b" stroke-width="2.1" stroke-linecap="round"/>
  </svg>`;
}

// A shaded, banded sphere with separate front and back arcs for the rings.
function orbit(){
  const rand=seed(826), ice=['#c0f4ff','#95aaff','#99e0f9','#bb8aee','#ecc9ff'];
  const stars=repeat(216,i=>{
    const x=rand()*960, y=rand()*350;
    return `<circle cx="${x}" cy="${y}" r="${.25+rand()*1.2}" fill="#e3efff" opacity="${.25+rand()*.7}"/>`;
  });
  const rings=side=>repeat(76,i=>{
    let w=164+rand()*108, h=w*.222;
    return `<path d="M${-w} 0a${w} ${h} 0 0 ${side} ${2*w} 0" stroke="${ice[i%5]}" stroke-width="${i%7===0?3:.78}" opacity="${(i%9===0?.6:.12)+rand()*.22}" fill="none"/>`;
  });
  return `<svg aria-hidden="true" class="cosmos" viewBox="0 0 960 350">
   <defs><clipPath id="planet"><circle r="130"/></clipPath>
   <radialGradient id="halo"><stop stop-color="#9884f9" stop-opacity=".8"/><stop offset=".65" stop-color="#4148ce" stop-opacity=".35"/><stop offset="1" stop-color="#3c38ae" stop-opacity="0"/></radialGradient>
   <radialGradient id="shade" cx=".24" cy=".13" r=".87"><stop stop-color="#f8ffff" stop-opacity=".95"/><stop offset=".22" stop-color="#98c8ff" stop-opacity=".3"/><stop offset=".42" stop-color="#704df6" stop-opacity=".14"/><stop offset=".74" stop-color="#120e46" stop-opacity=".83"/><stop offset=".94" stop-color="#090a2a" stop-opacity=".96"/><stop offset="1" stop-color="#544097" stop-opacity=".96"/></radialGradient>
   <radialGradient id="moon" cx=".2" cy=".12" r=".86"><stop stop-color="#fff"/><stop offset=".3" stop-color="#71cbff"/><stop offset=".88" stop-color="#2d287c"/><stop offset="1" stop-color="#100e36"/></radialGradient>
   <linearGradient id="flare"><stop stop-color="#a4f9ff" stop-opacity="0"/><stop offset=".75" stop-color="#d6f3ff"/><stop offset="1" stop-color="#fff"/></linearGradient></defs>
   <ellipse fill="url(#halo)" cx="644" cy="166" rx="340" ry="300"/>
   <g class="stars">${stars}</g>
   <g transform="translate(647 172) rotate(-19)">
   <ellipse fill="none" stroke="#95b9ff" opacity=".25" rx="388" ry="100"/>
   <ellipse fill="none" stroke="#95b9ff" opacity=".5" rx="292" ry="66"/>
   ${rings(1)}
   <circle r="131" fill="#738cff" stroke="#ace7ff" stroke-width="1.8"/>
   <g clip-path="url(#planet)">
   ${repeat(325,i=>{
      let y=i-154, bend=50-(y+141)*.11;
      return `<path d="M-137 ${y} Q4 ${y+bend} 137 ${y-4}" fill="none" stroke="${['#482985','#6888e9','#96c7f8','#5c51e7','#665ee6','#4d378b','#b5b9ff'][Math.floor(rand()*7)]}" stroke-width="${i%18===0?10:2}" opacity="${rand()*.5+.28}"/>`;
    })}
    <circle r="130" fill="url(#shade)"/></g>
   ${rings(0)}
   <circle cx="-297" cy="65" r="16" fill="url(#moon)" class="float"/>
   <circle cx="264" cy="-59" r="8" fill="url(#moon)"/>
   <path d="M-357-14H-230" stroke="url(#flare)" stroke-width="1.6" class="comet"/>
   </g>
   <g fill="#dcfcff" class="stars">${repeat(11,i=>`<path transform="translate(${260+rand()*680} ${rand()*340}) scale(${.23+rand()*.65})" d="M0-12 1.9-2 10 0 2 2 0 12-2 2-10 0-2-2Z"/>`)}</g>
   </svg>`;
}

// Copperplate-style library with layered hatching and fine architectural details.
function engraving(){
  const rand=seed(773),blocks=(x,y,n)=>repeat(n,i=>`<g transform="translate(${x+22*i} ${y})"><path fill="#322f29" d="M0 0h11v29H0z"/><path d="M5 0v29m-5-17h11" stroke="#faf5e8"/><path d="M-3-2h17M-3 31h17"/></g>`);
  const grove=(x,y,s)=>`<g transform="translate(${x} ${y}) scale(${s})">
   <path d="m-7 1 5-96L5 0M-2-47l-38-45M1-40l38-44" stroke-width="3" fill="url(#hatch)"/>
   ${repeat(82,i=>{let r=rand()*47,a=rand()*Math.PI*2;
       return `<ellipse cx="${Math.cos(a)*r}" cy="${-94+Math.sin(a)*r*1.16}" rx="${5+rand()*10}" ry="${6+rand()*8}" stroke-width=".55" fill="url(#hatch)"/>`})}</g>`;
  return `<svg class="woodcut" viewBox="0 0 625 260" fill="none" stroke="#302f28" aria-hidden="true">
  <defs><pattern id="hatch" patternUnits="userSpaceOnUse" width="3" height="3" patternTransform="rotate(26)"><path stroke-width="1.35" d="M1 0v3"/></pattern>
  <pattern id="lines" width="5" height="4" patternUnits="userSpaceOnUse"><path d="M0 1h5" stroke-width=".6"/></pattern></defs>
  <circle cx="429" cy="100" r="86" fill="#c63f22" stroke="none" class="redsun"/>
  ${repeat(24,i=>`<path stroke-width=".5" opacity=".63" d="M${65+rand()*440} ${22+rand()*100}h${rand()*77}"/>`)}
  <g stroke-width="1.8"><path d="M49 234V125l50-38h398l44 39v108" fill="#f7f1df"/><path d="m49 126 50-39h398l44 39Z" fill="url(#hatch)"/></g>
  <path d="M49 132h491v99H49Z" fill="url(#lines)"/>
  ${blocks(66,144,22)}${blocks(66,191,22)}
  <path stroke-width="4" d="M48 131h494M48 181h494M39 231h514"/>
  <path stroke-width="1.7" d="M255 93V65Q258 27 300 24Q343 27 345 65V93Z" fill="#faf4e5"/>
  <path d="M297 24V12h6v12M300 12V0M257 65h88v27h-88z" fill="url(#hatch)"/>
  ${repeat(13,i=>`<path d="M300 24 Q${255+i*7.5} 29 ${256+i*7.3} 65"/>`)}
  <path d="M201 105h201v130H201z" fill="#352e28"/>
  <path d="M178 116 300 52 422 116v9H178z" fill="#f9f5e9" stroke-width="2.5"/>
  <path d="M193 114 300 60 408 114Z" fill="url(#lines)"/>
  <circle cx="300" cy="94" r="15" fill="#f7f2e4" stroke-width="2"/><path d="M300 81v13l10 3"/>
  <path fill="#fffaf0" d="M191 125h218v10H191z"/>
  ${repeat(8,i=>`<g transform="translate(${196+i*27.5} 134)"><path d="M0 0h17v5l-2 4v79h4v5H-2v-5h4V9L0 5Z" fill="#faf4e4"/><path d="M1 6h14M4 10v74M7 10v74M11 10v74M14 10v74M2 86h14" stroke-width=".75"/></g>`)}
  <path fill="#f8f3e7" stroke-width="1.6" d="M173 243 190 227h222l16 16ZM184 232h233M180 237h240"/>
  ${grove(45,241,.82)}${grove(105,233,.68)}${grove(541,235,.91)}${grove(583,246,.58)}
  ${repeat(76,i=>`<path d="M${rand()*535} ${240+rand()*17}h${rand()*80}" stroke-width=".8"/>`)}
  <path class="flock" d="M129 45q10-2 14 5 3-8 13-9m7 22q9-4 14 2 1-8 13-11m-99 7q8 0 10 4 2-6 10-8" stroke-width="2"/>
  </svg>`;
}
