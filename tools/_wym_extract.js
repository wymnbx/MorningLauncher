// 从 WYM 指令生成器.html 提取全部数据表，输出 JSON
const fs = require('fs');
const path = require('path');

const htmlPath = process.argv[2];
const outPath = process.argv[3];
const html = fs.readFileSync(htmlPath, 'utf8');
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) throw new Error('no script');
let code = m[1];

// DOM 桩：任何属性访问都返回可调用/可赋值的代理
const makeStub = () => {
  const f = function () { return f; };
  return new Proxy(f, {
    get(t, k) {
      if (k === Symbol.toPrimitive) return () => '';
      if (k === 'toString') return () => '';
      if (k === 'length') return 0;
      if (k === 'value' || k === 'textContent' || k === 'innerHTML') return '';
      return makeStub();
    },
    set() { return true; },
    apply() { return makeStub(); },
    construct() { return makeStub(); },
    has() { return true; },
  });
};
const stub = makeStub();

const names = ['CMDS','ITEMS','LISTS','DV_RULES','NBT_JE','NBT_BE','NBT_TABS','CATCOLOR','CATS',
  'catName','MATS','MOBS','ENT_ALL','ENTX','JE_CMDS','JE_ADDS','JE_DROP','JE_OVER','SELBASE',
  'EFFS','ENCHS','RULES','PARTS','SOUNDS','SLOTS','STRUCTS','BIOMES','DMGS','OPS','TRACKS',
  'FEATS','ANIMS','ANIMSTATES','ENTEVS','OBJS','FNS','AREAS','STRUCTNAMES','SCENES','EVTIDS',
  'NUMRULES','NUMRULE_ALL','MOBEVENTS','TAGS','PICKICON','DVWOOD','DV16','DVSTONE','DVSTONE2',
  'DVSAND','DVQUARTZ','DVDIRT','DVPRISM','DVSKULL','DVFLOWER'];

const wrapped = code + '\n;return {' + names.map(n =>
  `${n}: (typeof ${n}!=='undefined'?${n}:null)`).join(',') + '};';

let data;
try {
  data = new Function('document', 'window', 'navigator', 'location', 'localStorage', 'alert', wrapped)
    (stub, stub, stub, stub, stub, () => {});
} catch (e) {
  console.error('EXEC FAIL:', e.message);
  console.error((e.stack || '').split('\n').slice(0, 6).join('\n'));
  process.exit(1);
}

const clean = {};
for (const k of names) if (data[k] != null) clean[k] = data[k];
// 去掉函数字段（CMDS 里没有函数，保险起见过滤）
const out = JSON.stringify(clean, (k, v) => typeof v === 'function' ? undefined : v);
fs.writeFileSync(outPath, out, 'utf8');
const stat = fs.statSync(outPath);
console.log('OK bytes=' + stat.size);
for (const k of names) {
  const v = clean[k];
  console.log(k + ': ' + (v == null ? 'null' : (Array.isArray(v) ? 'array ' + v.length : typeof v === 'object' ? 'object ' + Object.keys(v).length : String(v).length + ' chars')));
}
