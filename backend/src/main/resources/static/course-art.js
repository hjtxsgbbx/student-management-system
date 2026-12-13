/* Local course illustrations. Titles are used for recognition and a stable
   seed only. The SVG contains our paths, colours and numbers, never user text. */
const CourseArt = (() => {
  'use strict';
  // More specific names win, e.g. database over Java, JavaWeb over Web.
  // Each entry selects its engraving, ink palette and the way it is revealed.
  const subjects = [
    ['database','存储','indigo','query', /数据库|数据仓库|关系模型|sql|redis|mongo\s?db|database/],
    ['network','互联','ocean','link', /计算机网络|网络工程|物联网|通信原理|路由交换|computer networks?|internet of things/],
    ['ai','智网','iris','link', /人工智能|神经网络|机器学习|深度学习|大模型|自然语言处理|模式识别|计算机视觉|machine learning|deep learning|artificial intelligence|\bai\b/],
    ['tree','枝序','pine','branch', /数据结构|算法|离散数学|二叉树|algorithm|data structure/],
    ['stats','分布','ocean','rise', /统计|概率|大数据|数据分析|数据科学|数据可视化|statistics|probability|data (science|analysis)/],
    ['python','回环','ochre','coil', /python|py编程|爬虫/],
    ['java','架构','cinnabar','stack', /java(?!script)|spring\s*boot|后端开发|服务端开发/],
    ['web','界面','teal','assemble', /前端|网页|交互设计|界面设计|web|javascript|typescript|html|css|vue|react|ui设计/],
    ['chip','芯路','slate','link', /操作系统|计算机组成|单片机|嵌入式|数电|数字逻辑|电子技术|电路|微机|computer architecture|operating systems?/],
    ['code','编程','ink','type', /编程|程序设计|计算机|软件|移动开发|信息技术|应用开发|编译原理|c\+\+|c#|c\s*语言|programming|computer science/],
    ['matrix','矩阵','iris','assemble', /线性代数|矩阵|向量|linear algebra/],
    ['geometry','几何','ochre','orbit', /几何|工程制图|立体构成|geometry/],
    ['calculus','函数','indigo','plot', /微积分|高数|数学|代数|函数|方程|数学分析|calculus|math|algebra/],
    ['space','星轨','ink','orbit', /天文|航天|宇宙|星空|astronomy|cosmology/],
    ['physics','原子','ocean','orbit', /物理|光学|量子|热力学|电磁|力学|physics|quantum/],
    ['chemistry','分子','teal','link', /化学|有机合成|材料科学|chemistry/],
    ['biology','双链','pine','loop', /生物|遗传|基因|细胞|生命科学|biology|genetics/],
    ['health','脉动','wine','plot', /医学|护理|健康|临床|解剖|生理|药理|急救|medicine|nursing/],
    ['geography','经纬','jade','orbit', /地理|地球|地图|测绘|遥感|geography|geology/],
    ['sea','潮汐','ocean','wave', /海洋|水文|流体|航海|水利|oceanography/],
    ['nature','生长','pine','branch', /植物|园林|农学|园艺|生态|环境|森林|botany|ecology/],
    ['architecture','筑造','ochre','assemble', /建筑|土木|结构设计|室内设计|城市规划|architecture/],
    ['machine','机巧','slate','orbit', /机械|工程训练|自动化|机器人|机械制图|mechanic|robotics/],
    ['music','弦音','iris','chord', /音乐|钢琴|合唱|声乐|乐理|器乐|吉他|作曲|music|piano/],
    ['photo','光影','ink','orbit', /摄影|摄像|电影|影视|视频|photography|cinema/],
    ['art','丹青','cinnabar','brush', /绘画|画法|国画|油画|美术|水彩|山水|素描|色彩|写生|艺术|构图|设计基础|视觉传达|painting|fine arts?|drawing/],
    ['language','译语','teal','type', /英语|英文|听力|口语|外语|日语|法语|德语|汉语|翻译|俄语|西班牙语|雅思|托福|english|language|ielts/],
    ['history','史迹','cinnabar','stack', /历史|近代史|考古|文明史|中国史|世界史|文化遗产|history/],
    ['literature','笔墨','wine','brush', /文学|语文|诗|阅读|写作|书法|古文|汉字|经典|小说|literature|writing/],
    ['law','衡律','indigo','balance', /法律|法学|[民刑商宪]法|法规|道德与法治|\blaw\b/],
    ['finance','盈衡','jade','rise', /经济|金融|会计|财务|证券|贸易|商业|管理学|市场营销|财税|economics|finance|accounting/],
    ['mind','心智','iris','loop', /心理|教育学|社会学|哲学|逻辑|思政|政治|psychology|philosophy/],
    ['sport','竞速','wine','wave', /体育|田径|运动|体能|健身|篮球|排球|足球|游泳|sports?|physical education/],
    ['atlas','山川','slate','ridge', /.*/]
  ];
  // Null keys use the original list above, so a release never repaints older courses.
  const additions = [
    ['tea','茶席','pine','steep', /茶叶|茶艺|茶道|茶席|品茗|制茶|茶学|茶文化|茶园|\btea\b/],
    ['clay','陶轮','cinnabar','potter', /陶瓷|陶艺|制陶|陶轮|瓷器|陶土|pottery|ceramics/],
    ['air','飞行','ocean','rotor', /无人机|飞行器|飞行实训|航拍|低空经济|drone|uav/],
    ['bean','咖啡','ochre','loop', /咖啡|意式拉花|手冲壶|coffee|espresso|barista/],
    ['dance','舞韵','wine','wave', /舞蹈|舞剧|芭蕾|民族舞|街舞|dance|ballet/],
    ['food','烹饪','ochre','rise', /烹饪|烘焙|烹调|食品|烹制|美食|面点|膳食|烘培|culinary|cookery|baking/],
    ['textile','织锦','iris','weave', /编织|纺织|织造|刺绣|服装|缝纫|textile|fashion/],
    ['stage','戏台','cinnabar','assemble', /戏剧|戏曲|京剧|戏文|舞台|话剧|戏法|theatre|theater/],
    ['garden','花艺','jade','branch', /插花|花艺|花卉|花束|floristry/]
  ];
  const patterns = [subjects.at(-1), ['brocade','锦纹','wine','bloom'],
    ['lattice','窗棂','pine','weave'], ['cosmos','星图','ink','orbit']];
  const themes = [...subjects.slice(0,-1),...additions,...patterns];
  const index = new Map(themes.map(row=>[row[0],row]));
  const neutral = id => patterns.some(row=>row[0]===id);
  const normalize = name => String(name||'').normalize('NFKC').toLowerCase().replace(/\s+/g,' ').trim();
  function matches(name) {
    const text = normalize(name);
    if (/艺术体操|竞技体操|健美操/.test(text)) return ['sport'];
    if (/机器翻译/.test(text)) return ['language','ai'];
    const found=[...additions,...subjects.slice(0,-1)].filter(row=>row[4].test(text)).map(row=>row[0]);
    // A single technical term often contains a broader one.
    if (found.includes('java')) return found.filter(id=>!['web','code'].includes(id));
    if (found.includes('bean')) return found.filter(id=>id!=='food');
    return found;
  }
  function automatic(name) {
    const found=matches(name);
    if (!found.length) {
      const {seed}=describe({name});
      return 'v1.'+patterns[seed % patterns.length][0];
    }
    const pair=found.length>1 && /与|和|及|融合|交叉|·|[+&／/]|\band\b|机器翻译/i.test(name);
    return 'v1.'+found.slice(0,pair?2:1).join('.');
  }
  const palette = {
    indigo:['#234571','#26486a','#253d65'], ocean:['#185772','#23506d','#19536b'],
    iris:['#554274','#483764','#57345d'], pine:['#2d553f','#365639','#284a3b'],
    jade:['#15564e','#245047','#235956'], teal:['#116061','#185356','#20535b'],
    cinnabar:['#963e29','#893826','#87332b'], ochre:['#7b4826','#775029','#6c402c'],
    slate:['#394d61','#414756','#334755'], ink:['#273651','#30304d','#293955'],
    wine:['#833846','#763340','#753749']
  };
  const paper = {query:'leaf', coil:'wave', stack:'fold', assemble:'scroll', type:'scroll', plot:'scroll', chord:'scroll',
    wave:'wave', loop:'wave', ridge:'fold', rise:'fold', link:'leaf', branch:'leaf',
    steep:'scroll',potter:'fold',rotor:'leaf',bloom:'wave',weave:'fold'};
  function describe(course) {
    const name = normalize(course.name);
    const [version,primary,secondary] = String(course.coverKey || '').split('.');
    const chosen = version==='v1' && index.get(primary);
    const [motif,scene,ink,gesture] = chosen || subjects.find(entry => entry[4].test(name));
    const extra = chosen && secondary!==primary && !neutral(primary) && !neutral(secondary) ? index.get(secondary) : null;
    let seed = 2166136261;
    for (const char of name || String(course.courseId)) seed = Math.imul(seed ^ char.codePointAt(0),16777619) >>> 0;
    const swatches = palette[ink];
    return {motif,scene:extra ? scene+' · '+extra[1] : scene,gesture,secondary:extra?.[0],seed,color:swatches[seed % swatches.length],binding:paper[gesture] || 'leaf'};
  }

  const repeat = (count, draw) => Array.from({length:count},(_,i) => draw(i)).join('');
  const gold = '#ffda91', silk = '#fff1cb', ground = 'var(--cloth)';
  const line = (d,width=1.35,fill='none') => `<path d="${d}" stroke-width="${width}" fill="${fill}"/>`;
  const trace = (d,width=2) => `<path data-trace="" pathLength="1" d="${d}" stroke-width="${width}"/>`;
  const dot = (x,y,r=3,fill=gold) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}"/>`;
  const ring = (x,y,rx,ry,fill='none') => `<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="${fill}"/>`;
  const block = (x,y,w,h,r=3,fill=ground) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}"/>`;
  const part = svg => `<g data-part="">${svg}</g>`;
  const at = (x,y,svg,angle=0) => `<g transform="translate(${x} ${y}) rotate(${angle})">${svg}</g>`;
  const muted = (svg,alpha=.45) => `<g opacity="${alpha}">${svg}</g>`;
  const ray = (n,r,offset=0) => repeat(n,i => at(0,0,line(`M0 ${-r}v${i%3?4:8}`,.9),i*360/n+offset));
  const polar = (angle,r) => [Math.round(r*Math.cos(angle)),Math.round(r*Math.sin(angle))];
  const polygon = (n,r,angle=0) => 'M'+Array.from({length:n},(_,i)=>polar(angle+2*Math.PI*i/n,r)).join('L')+'Z';
  const mesh = (nodes,edges) => trace(edges.map(([a,b])=>`M${nodes[a]}L${nodes[b]}`).join(''),1.5) +
    nodes.map(([x,y],i)=>part(dot(x,y,i%3?5:8,ground)+dot(x,y,i%3?1.5:3))).join('');
  const axes = () => muted(repeat(7,i => line(`M${i*17-51} -51v102 M-55 ${i*17-51}h110`,.55)),.5)+line('M-67 0H67M0 54V-54',1);
  const peak = (x,y) => at(x,y, line('M-23 18L-5 -16 1 -10 6 -23 28 18Z',1.4,ground)+line('M-12 -3l7 -13 4 6 7 -13 10 19 -10 -6 -4 8 -6 -4Z',.8,gold));
  const symbol = {
    database: () => repeat(3,i=>part(at(0,19-i*27,
      line('M-47 0v21a47 15 0 0 0 94 0V0',1.8,ground)+ring(0,0,47,15,ground)+
      muted(ring(0,0,39,11))+dot(-34,18,2)+dot(-26,20,2)+trace('M-10 22q21 2 43 -3',1.3))))+
      part(at(41,29,ring(0,0,16,16,ground)+trace('M12 12L25 25',5)+trace('M-10 0Q-9 -10 0 -10',2))),
    java: () => repeat(3,i=>part(at(0,27-26*i,
      line('M-61 0L0 -25 61 0V7L0 33 -61 7Z',1.45,ground)+line('M-61 0L0 25 61 0 M0 25v8')+
      (i===2?trace('M-13 -8l-16 6 14 7 M13 -8l16 6 -14 7 M6 -13L-6 11',2.6):muted(line('M-52 1L0 21 52 1')))+
      repeat(3,k=>dot(31+k*6,15-k*2.5,1.2)))))+muted(line('M-70 -21v42M70 -21v42M0 62v11',.7)),
    web: () => part(block(-60,-46,102,77,5)+line('M-60 -31H42')+repeat(3,i=>dot(-51+i*7,-39,1.4)))+
      part(block(-48,-19,34,36,1)+line('M-48 17l12-17 9 8 5-6 8 9')+dot(-23,-10,3))+
      part(trace('M-4 -18H27 M-4 -8H12 M-4 2H20',2))+
      part(block(12,-7,48,58,6)+line('M12 33H60M25 42H47')+trace('M30 5l-9 8 9 7M42 5l9 8 -9 7 M38 2l-5 22',1.9)),
    python: () => {
      const loop='M-58 48C-43 48 -29 57 5 49C87 29 42 8 -3 3C-85 -5 -42 -39 -6 -41Q20 -44 34 -34';
      return part(line(loop,17,ground)+trace(loop,13)+line(loop,8,ground))+
        part(at(39,-32,ring(0,0,16,11,ground)+dot(6,-3,2.5)+trace('M14 1h10l5 -4M24 1l5 4',1.6),23))+
        part(trace('M-15 -28L-5 -21 -15 -14M1 -14H14',2.2))+
        part(repeat(5,i=>dot(-17+i*7,7+i*1.1,1.5,ground)));
    },
    code: () => part(block(-62,-43,124,86,7)+line('M-62 -27H62')+repeat(3,i=>dot(-51+i*7,-35,1.4)))+
      part(trace('M-41 -12l16 15 -16 15M-10 18H15',3.6))+part(block(27,-7,7,26,0,gold)),
    chip: () => repeat(4,i=>at(0,0,part(repeat(5,k=>line(`M${-25+k*12} -32v-18`,1.6)+dot(-25+k*12,-52,2.5))),90*i))+
      part(block(-34,-34,68,68,6)+block(-23,-23,46,46)+trace('M-12 -13V13H12V-4H0V3',2)),
    tree: () => mesh([[0,-47],[-34,-10],[34,-10],[-54,32],[-18,32],[18,32],[54,32]],[[0,1],[0,2],[1,3],[1,4],[2,5],[2,6]]),
    network: s => mesh(Array.from({length:7},(_,i)=>polar(i*Math.PI/3+s*.6,i===6?0:52)),
      [[0,1],[1,2],[2,3],[3,4],[4,5],[5,0],[0,6],[1,6],[2,6],[3,6],[4,6],[5,6]]),
    ai: () => {
      const layers=[[-55,3],[-19,5],[19,4],[55,2]].map(([x,n])=>Array.from({length:n},(_,i)=>[x,22*(i-(n-1)/2)]));
      return muted(layers.slice(1).map((layer,i)=>trace(layers[i].map(a=>layer.map(b=>'M'+a+'L'+b).join('')).join(''),.9)).join(''),.76)
        +layers.map(layer=>part(layer.map(([x,y])=>dot(x,y,5,ground)+dot(x,y,1.6)).join(''))).join('');
    },
    stats: s => axes()+repeat(9,i=>{const h=5+68*Math.exp(-((i-3.5-s)**2)/6);
      return part(block(12*i-52,39-h,9,h,1,i===4?gold:ground))})+trace('M-64 34C-18 32 -31 -51 0 -51S22 30 64 34',2.5),
    calculus: s => axes()+muted(repeat(11,i=>line(`M${i*4} 0v${-Math.round(Math.sin(i*.28)*32)}`,.9)))+
      part(trace(`M-65 14C-38 ${93+s*9} -13 -90 17 -32S44 38 68 -21`,2.8))+
      part(dot(17,-32,4)+line('M-6 -60L42 1',1.3)),
    geometry: () => part(dot(0,0,53,'none')+line(polygon(6,53)))+
      part(trace(polygon(3,53,-Math.PI/2))+dot(0,0,26,'none'))+part(line(polygon(4,37,.785))+dot(0,0,4)),
    matrix: s => trace('M-42 -48H-55V48H-42M42 -48H55V48H42',2.5)+repeat(9,i=>
      part(at((i%3-1)*29,(Math.floor(i/3)-1)*29,dot(0,0,4+(i*7+Math.floor(s*3))%7,i%4?'none':gold)))),
    space: s => repeat(3,i=>part(at(0,0,ring(0,0,31+i*16,12+i*8)+dot(31+i*16,0,3+i),-28+i*5+s*8)))+
      part(dot(0,0,19,gold)+muted(line('M-15 -6q18 10 32 1M-15 4Q2 13 16 5',1,ground))),
    physics: s => repeat(3,i=>part(at(0,0,ring(0,0,61,19)+dot(61,0,4),i*60+s*18)))+part(dot(0,0,9)),
    chemistry: () => repeat(3,i=>at([0,-25,25][i],[-18,25,25][i],part(trace(polygon(6,28,Math.PI/6))+dot(0,0,16,'none'))))+
      part(line('M-24 -32l-17 -9 M24 -32l17 -9 M49 11l11 -7')+dot(-44,-43,5)+dot(44,-43,5)+dot(60,4,4)),
    biology: () => at(0,0,repeat(13,i=>{
      const x=(i-6)*10, y=Math.round(Math.cos(i*.52)*20);
      return part(line(`M${x} ${-y}V${y}`)+dot(x,y,2.8)+dot(x,-y,2.8))})+
      trace('M-60 20C-30 20 -30 -20 0 -20S30 20 60 20M-60 -20C-30 -20 -30 20 0 20S30 -20 60 -20',2.3),-39),
    health: () => part(trace('M0 49Q-57 11 -51 -19C-48 -48 -14 -54 0 -29C17 -54 48 -48 51 -19Q57 11 0 49',2.4))+
      part(trace('M-71 1H-27L-18 -11 -7 19 6 -22 14 9 22 1H71',2.5)),
    geography: () => part(dot(0,0,47,'none')+ring(0,0,22,47)+line('M-47 0H47M-40 -24H40M-40 24H40M0 -47V47'))+
      part(at(0,0,trace('M0 -58A58 58 0 0 1 0 58 M0 -63V63',2.7),23))+part(line('M0 54v7m-21 0H21',2)),
    sea: s => repeat(3,j=>part(at(j%2?-17:0,12*j-24,
      repeat(5,k=>line(`M-75 ${6*k}Q-38 ${-32-s*7+6*k} 0 ${6*k}T75 ${6*k}`,k?1:2))))),
    nature: () => trace('M-27 53Q9 -9 25 -50',2.3)+repeat(7,i=>part(at(-21+i*6,40-i*13,
      line('M0 0Q12 -19 39 -18Q30 8 0 0Z',1.3,ground)+line('M0 0L33 -15'),i%2?-8:-117))),
    architecture: () => part(trace('M-65 48H65M-56 41H56M-45 34H45',2))+
      repeat(5,i=>part(at(-39+i*19.5,0,block(-4,-16,8,49,0)+block(-7,-21,14,5,1))))+
      part(line('M-63 -22L0 -53 63 -22Z',2,ground)+line('M-40 -28L0 -46 40 -28Z')+dot(0,-34,3)),
    machine: () => repeat(2,i=>at(i?35:-22,i?-22:11,part(
      repeat(12,k=>at(0,0,block(-4,i?-29:-45,8,10,1,gold),30*k))+
      dot(0,0,i?21:37,ground)+dot(0,0,i?12:27,'none')+dot(0,0,i?5:9,gold)))),
    music: s => repeat(5,i=>line(`M-70 ${-8+8*i}C-30 ${-38+8*i} 32 ${18+8*i} 70 ${-14+8*i}`,.85))+
      repeat(4,i=>part(at(-49+i*31,10+Math.round(14*Math.sin(i*2+s*4)),
        ring(0,0,8,5,gold)+trace('M7 0v-39q15 6 11 15',2),-12))),
    photo: () => dot(0,0,54,'none')+dot(0,0,47,ground)+repeat(6,i=>at(0,0,part(line('M0 -47L22 -13H-10L-31 -35A47 47 0 0 1 0 -47Z',1.4,ground)),60*i)),
    art: s => part(dot(37,-31,17,gold))+part(peak(-32,6)+peak(6,-5)+peak(33,11))+
      repeat(6,i=>part(trace(`M-67 ${26+i*5}Q-27 ${14+i*6} 6 ${25+i*4}T${67-i*5} ${22+i*4+s*8}`,i===0?2.5:1.1)))+
      part(at(-25,-7,line('M-6 16L-2 -49H3L6 16Z',1.3,ground)+line('M-6 18Q-12 29 0 43Q-2 32 6 24L6 18Z',1.5,gold),35)),
    language: () => part(block(-57,-40,76,53,12)+line('M-43 12l-6 14 22 -14',1.4,ground)+trace('M-41 -21h38M-41 -10h25',2))+
      part(block(-8,-7,65,46,10)+line('M20 38l18 12 -4 -12',1.4,ground)+trace('M13 27l10 -23 10 23 M17 18H29',2)),
    history: () => part(line('M-64 45H64L50 36H-49Z',1.6,ground))+
      repeat(3,i=>part(at(0,20-i*26,
        line('M-35 -6H35V16H-35Z',1.5,ground)+repeat(5,k=>block(-28+k*12,-2,7,18,1))+
        line(`M${-61+i*10} -11Q-38 0 0 -29Q38 0 ${61-i*10} -11L35 -4H-35Z`,1.6,ground))))+trace('M0 -56v-9'),
    literature: () => part(line('M0 -25Q-24 -44 -59 -33V33Q-23 25 0 43Q23 25 59 33V-33Q24 -44 0 -25V43',1.8,ground))+
      repeat(4,i=>part(trace(`M-48 ${-19+i*11}q24 -2 37 6 M11 ${-13+i*11}q20 -9 37 -6`,1.2)))+
      part(line('M13 20Q8 -28 55 -54Q56 -8 13 20Z',1.7,ground)+trace('M6 30L46 -41',2)),
    law: () => part(line('M0 -43V42 M-23 49H23L12 42H-12Z',2,gold)+dot(0,-44,5))+
      part(trace('M-47 -30H47 M-42 -30L-62 12H-22L-42 -30 M42 -30L22 12H62L42 -30',1.6)+line('M-62 12q20 27 40 0ZM22 12q20 27 40 0Z',1.5,gold)),
    finance: s => repeat(5,i=>part(block(-52+22*i,32-i*13,14,12+i*13,1,i===4?gold:ground)))+
      part(trace(`M-61 10L-30 -14 -7 -7 14 -29 31 -24 56 ${-50-s*4}`,2.5)+dot(56,-50,4)),
    mind: () => part(trace('M-29 47V26Q-68 -28 -20 -49Q30 -67 40 -21L55 6H37V29H13V48',2.3))+
      part(trace('M14 2C-24 25 -47 -13 -22 -29C7 -49 25 -16 4 -10Q-13 -4 -10 -19',2))+dot(-10,-19,3),
    sport: () => at(0,0,repeat(4,i=>part(block(-65+i*6,-38+i*6,130-i*12,76-i*12,38-i*6,'none')))+part(line('M0 -38v18M8 -38v18',2)+dot(-20,-26,5)),-24),
    tea: () => trace('M-44 2Q-40 36 -8 39H6Q34 34 38 2ZM-51 42Q0 56 49 42M38 6C64 -6 59 23 34 20')+
      part(trace('M-5 -7Q-38 -7 -44 -40Q-7 -40 -5 -7L-32 -31'))+
      part(trace('M1 -7Q-2 -46 35 -57Q40 -22 1 -7L26 -46'))+trace('M50 -5C70 -29 37 -25 53 -48'),
    clay: () => part(trace('M-22 -50H22L17 -40C8 -14 63 -25 34 28L23 45H-23L-34 28C-63 -25 -8 -14 -17 -40Z'))+
      trace('M-20 -38Q0 -33 20 -38M-39 -4Q0 7 39 -4M-38 17Q0 30 38 17M-50 52Q0 62 50 52M-64 45H-28 M28 45H64')+
      repeat(5,i=>part(trace(`M${-35+i*14} 8q7 -12 14 0q-7 12 -14 0`))),
    air: () => trace('M-80 44Q-25 61 8 43T78 44M-42 -30L42 30M-42 30L42 -30')+
      part(block(-15,-13,30,26,7)+dot(0,0,6))+
      [[-42,-30],[42,-30],[-42,30],[42,30]].map(([x,y])=>at(x,y,part(ring(0,0,19,19)+trace('M-10 11L10 -11M-11 -10L11 10'))+dot(0,0,3))).join(''),
    bean: () => ring(0,0,43,43)+ring(0,0,37,37)+trace('M42 -8C72 -24 72 24 42 8M0 27V-6')+
      repeat(3,i=>part(trace(`M0 ${18-i*11}q-25 -2 -23 -18q17 -1 23 18q6 -19 23 -18`)))+
      part(trace('M-47 -26C-73 -20 -75 -53 -55 -54C-39 -55 -34 -32 -47 -26M-64 -51Q-49 -43 -56 -29')),
    dance: () => part(dot(-3,-42,9))+part(trace('M-58 -4Q-3 -61 38 -25M4 -32Q-18 -10 3 0T36 51M2 0Q-11 22 -60 22',3))+
      part(trace('M-66 -33C-40 -59 74 -34 56 -3S-38 48 -37 21S49 19 61 45')),
    food: () => part(trace('M-58 -6H58Q51 35 14 39H-14Q-51 35 -58 -6ZM-20 45H20M-52 5H52'))+
      repeat(3,i=>part(trace(`M${i*20-24} -16q11 -7 2 -19t3 -19`)))+trace('M9 -6L56 -52M21 -6L67 -45'),
    textile: () => repeat(7,i=>part(trace(`M-49 ${i*14-42}l28 -14 42 28 28 -14M${i*14-42} -49l14 28 -28 42 14 28`,1.4)))+
      part(line('M-61 55L47 -53Q57 -62 53 -50ZM38 -40L49 -51',1.5,gold)),
    stage: () => trace('M-62 45V-49H62V45M-67 48H67M-46 -48Q0 8 46 -48')+
      [-1,1].map(d=>part(trace(`M${d*17} -48Q${d*33} -8 ${d*52} 0L${d*29} 43H${d*60}M${d*44} 0H${d*60}`))).join('')+
      part(trace('M0 -8L5 6L20 6L8 16L13 31L0 22L-13 31L-8 16L-20 6L-5 6Z')),
    garden: () => trace('M-2 48Q-4 10 -30 -14M0 48L4 -30M0 48Q9 8 37 -10M-25 20L0 56L27 20Z')+
      [[-30,-13],[3,-34],[35,-10]].map(([x,y])=>at(x,y,part(repeat(6,k=>at(0,0,ring(0,-11,6,9),k*60))+dot(0,0,5)))).join(''),
    brocade: s => {
      const count=5+Math.floor(s*6);
      return repeat(count,i=>at(0,0,part(trace(`M0 -4Q${13+s*20} -23 0 -58Q${-13-s*20} -23 0 -4`)),i*360/count))+dot(0,0,7);
    },
    lattice: s => repeat(4,i=>at(0,0,part(trace(`M0 0V-51H50V-12H13V-38H${32+s*10}V-25H24`)),i*90))+dot(0,0,5),
    cosmos: s => repeat(6,i=>at(0,0,part(ring(0,0,18+i*8,12+i*4)+dot(18+i*8,0,i%2?3:5)),s*180+i*29))+dot(0,0,9),
    atlas: s => repeat(8,i=>part(trace(`M-74 ${27+i*4}Q${-61+s*48} ${-28+i*6} -13 ${-19+i*7}T20 ${-30+i*6}Q48 ${-5+i*6} 76 ${-30+i*8}`,1.4)))+part(dot(-22+s*31,-35,14))
  };

  function print({motif,gesture,seed,binding,secondary}) {
    // Seeded registration marks and a different constellation for every title.
    let value = seed;
    function random() {
      value = (Math.imul(1664525,value)+1013904223) >>> 0;
      return value / 4294967296;
    }
    const stars = repeat(18,i => {
      const [x,y] = polar(random()*Math.PI*2,64+random()*38);
      return i%5 ? dot(x,y,.45+random()*.7) : at(x,y,line('M0 -4v8M-4 0h8',1));
    });
    // Disciplines have different supporting geometry as well as different symbols.
    const guides = () => muted(repeat(9,i=>line(`M-113 ${i*18-72}H115 M${22*i-88} -75V76`,.7)),.25);
    const layers = () => muted(repeat(5,i=>at(0,i*16-30,line('M-98 -12L0 28 98 -12M-98 -12L0 -52 98 -12',.9))),.25);
    const staff = () => muted(repeat(10,i=>line(`M-122 ${i*6-4}C-57 ${i*6-90} 57 ${i*6+60} 119 ${i*6-60}`,1)),.25);
    const border = muted(dot(0,0,65,'none')+ray(48,72,random()*30),.32);
    const latitude = muted(repeat(5,i=>at(0,0,ring(0,0,102+i*6,62+i*5),random()*15-35)),.16);
    let backdrop = latitude+border;
    if (['assemble','type','plot','rise','link','query'].includes(gesture)) backdrop = guides()+muted(border,.65);
    if (['stack','balance'].includes(gesture)) backdrop = layers();
    if (['wave','chord','brush','ridge','branch'].includes(gesture)) backdrop = staff();
    const size = (.91+random()*.09).toFixed(3);
    let seal = `<g transform="scale(${size})" stroke="${silk}">${symbol[motif](random())}</g>`;
    if (secondary) {
      const companion = `<g data-secondary="${secondary}" data-gesture="${index.get(secondary)[3]}" stroke="${silk}" transform="translate(45 23)">
        ${ring(0,0,34,34,ground)}<g transform="scale(.42)">${symbol[secondary](random())}</g></g>`;
      seal = `<g transform="translate(-22 -8) scale(.82)">${seal}</g>${companion}`;
    }
    return `<svg class="etch frontispiece" viewBox="0 0 240 154" data-motif="${motif}" data-gesture="${gesture}" data-binding="${binding}" aria-hidden="true" fill="none" stroke="${gold}" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round">${at(130,77,backdrop+stars+seal)}</svg>`;
  }
  // Small spines in the list and dashboard only have room for the main symbol.
  function thumbnail(course, className='cover-thumb') {
    const {motif,color,seed}=describe(course);
    return `<span class="${className}" style="--cloth:${color}" aria-hidden="true">
      <svg viewBox="-80 -72 160 144" class="cover-mini" fill="none" stroke="${silk}"
        data-motif="${motif}" stroke-linecap="round" stroke-linejoin="round">${symbol[motif]((seed % 1000)/1000)}</svg></span>`;
  }
  function jacketArt(course) {
    const art = describe(course);
    return {...art,print:print(art)};
  }

  // Traces, nodes and layers move in the same coordinate space as the cover.
  // The caller owns these players, including cancellation on input/navigation.
  const poses = {
    query: i => i===3 ? {translate:'-52px -49px',scale:'.7'} : {translate:'0 -10px',scale:'1 .58'},
    coil: i => i===1 ? {rotate:'-28deg',translate:'-18px -4px'} : {scale:'.85',rotate:'-18deg'},
    stack: i => ({translate:'0 '+(24-i*5)+'px',scale:'.88'}),
    assemble: i => ({translate:(i%2?20:-20)+'px 0',scale:'.9'}),
    type: () => ({clipPath:'inset(0 100% 0 0)'}),
    plot: () => ({clipPath:'inset(0 95% 0 0)'}),
    link: () => ({scale:'.18'}),
    branch: () => ({translate:'0 -14px',scale:'.5'}),
    rise: () => ({scale:'1 .08',transformOrigin:'center bottom'}),
    orbit: i => ({rotate:(i%2?-65:54)+'deg',scale:'.78'}),
    loop: i => ({rotate:(i%2?42:-42)+'deg',translate:(i%2?13:-13)+'px 0'}),
    wave: i => ({translate:(i%2?-19:19)+'px 10px'}),
    brush: () => ({clipPath:'inset(0 100% 0 0)',rotate:'-5deg'}),
    chord: i => ({translate:'0 '+(i%2?-18:22)+'px',rotate:'13deg'}),
    balance: () => ({rotate:'-14deg'}),
    steep: i => ({rotate:(i?22:-22)+'deg',scale:'.32',transformOrigin:'center bottom'}),
    potter: i => i===0 ? {scale:'1 .18',transformOrigin:'center bottom'} : {translate:'-10px 0',scale:'.65'},
    rotor: () => ({rotate:'-145deg',scale:'.45'}),
    bloom: () => ({rotate:'-34deg',scale:'.14'}),
    weave: i => ({translate:i%2?'0 -24px':'26px 0'}),
    ridge: () => ({translate:'0 22px',scale:'1 .6'})
  };
  function animate(svg,play) {

    const parts = svg.querySelectorAll('[data-part]');
    const span = Math.max(1,parts.length-1);
    for (const [i,node] of parts.entries()) {
      const gesture = node.closest('[data-gesture]').dataset.gesture;
      const start = .06 + .29*i/span;
      const pose = {...poses[gesture](i),opacity:.16};
      const rest = {opacity:1,scale:'1',rotate:'0deg',translate:'0 0',clipPath:pose.clipPath ? 'inset(0 0 0 0)' : 'none'};
      const frames = gesture === 'balance' && i ? [pose,{rotate:'6deg',opacity:1},rest] : [pose,rest];
      const player = play(node,frames,start,start+.49,'cubic-bezier(.23,.7,.26,1)');
      player.id = 'illustration-'+gesture;
    }
    for (const node of svg.querySelectorAll('[data-trace]')) {
      const player = play(node,[{strokeDasharray:'1 1',strokeDashoffset:1},{strokeDasharray:'1 1',strokeDashoffset:0}],.09,.8,'ease-in-out');
      player.id = 'illustration-trace';
    }
  }
  return {describe,jacketArt,thumbnail,animate,automatic,matches,neutral,
    choices:themes.map(([id,label])=>({id,label}))};
})();
