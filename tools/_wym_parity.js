// 对拍：用原 HTML 的生成逻辑产出期望值，供 Python 端复算比较
const fs = require('fs');
const html = fs.readFileSync(process.argv[2], 'utf8');
const code = html.match(/<script>([\s\S]*?)<\/script>/)[1];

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
const wrapper = code + `
;return {
  CMDS, JE_CMDS, NBT_JE, NBT_BE, NBTS_REF: NBTS,
  setState(id,VV,ADVv,ver){curId=id;V=VV;ADV=ADVv;VER=ver;},
  setEns(list){ENS=list;},
  run(){return {cmd: build(), extra: extraCmds(), warnLen: (typeof nbtWarn!=='undefined'?nbtWarn:'')};},
  nbtVal(d,e){return nbtValOf(d,e);},
  nbtBuild(state,mode,item,ver){VER=ver||'be'; NBTS={zz:state}; nbtKey='zz'; nbtMode=mode; V.item=item; return nbtBuildStr();},
  nbtKeyFmt(k){return nbtKeyFmt(k);}
};`;
const api = new Function('document','window','navigator','location','localStorage','alert', wrapper)
  (stub, stub, stub, stub, stub, () => {});

const cases = [];
const NBT_CASES = [];

function defaults(cmd) {
  const V = {}, ADV = {};
  cmd.p.forEach(p => {
    if (!(p.k in V)) V[p.k] = p.v !== undefined ? p.v : '';
    if (p.advDef) ADV[p.k] = { r: p.advDef.r || '', type: p.advDef.type || '', m: p.advDef.m || '',
      name: p.advDef.name || '', tag: p.advDef.tag || '', c: p.advDef.c || '', raw: '' };
  });
  return { V, ADV };
}

function runOne(cmd, V, ADV, ver, ens) {
  api.setState(cmd.id, V, ADV, ver);
  api.setEns(ens || []);
  const r = api.run();
  return { cmd: r.cmd, extra: r.extra };
}

for (const [ver, pool] of [['be', api.CMDS], ['je', api.JE_CMDS]]) {
  for (const cmd of pool) {
    const base = defaults(cmd);
    cases.push({ ver, id: cmd.id, V: base.V, ADV: base.ADV, ens: [] });

    for (const p of cmd.p) {
      if (p.t === 'sel') {
        const ADV = JSON.parse(JSON.stringify(base.ADV));
        ADV[p.k] = { r: '10', type: 'zombie', m: '!c', name: '阿明', tag: 'boss', c: '3', raw: '' };
        cases.push({ ver, id: cmd.id, V: base.V, ADV, ens: [], note: 'adv:' + p.k });
        const ADV2 = JSON.parse(JSON.stringify(base.ADV));
        ADV2[p.k] = { r: '', type: '', m: '', name: '', tag: '', c: '', raw: '@e[type=creeper]' };
        cases.push({ ver, id: cmd.id, V: base.V, ADV: ADV2, ens: [], note: 'raw:' + p.k });
        const V2 = Object.assign({}, base.V, { [p.k]: '' });
        cases.push({ ver, id: cmd.id, V: V2, ADV: base.ADV, ens: [], note: 'empty:' + p.k });
      } else if (['num','text','combo','item','pick','data','area'].includes(p.t)) {
        const V2 = Object.assign({}, base.V, { [p.k]: '' });
        cases.push({ ver, id: cmd.id, V: V2, ADV: base.ADV, ens: [], note: 'empty:' + p.k });
        const V3 = Object.assign({}, base.V, { [p.k]: p.t === 'num' ? '64' : 'Xv' });
        cases.push({ ver, id: cmd.id, V: V3, ADV: base.ADV, ens: [], note: 'set:' + p.k });
      }
    }
    if (cmd.p.some(p => p.t === 'enchm') && ver === 'be') {
      cases.push({ ver, id: cmd.id, V: base.V, ADV: base.ADV,
        ens: [{ id: 'sharpness', lvl: '5' }, { id: 'unbreaking', lvl: '3' }], note: 'ens' });
    }
    if (cmd.p.some(p => p.t === 'nbt')) {
      for (const comp of ['', '[minecraft:custom_name="测试"]', '[minecraft:max_stack_size=64]']) {
        const V2 = Object.assign({}, base.V, { nbt: comp, comp });
        cases.push({ ver, id: cmd.id, V: V2, ADV: base.ADV, ens: [], note: 'nbt:' + comp });
      }
    }
  }
}

// NBT 单元：每个标签、每种类型、不同值
const nbtSets = [['je', api.NBT_JE], ['be', api.NBT_BE]];
for (const [ver, defs] of nbtSets) {
  for (const tab of ['item', 'entity', 'block']) {
    for (const d of (defs[tab] || [])) {
      const values = [d.def === undefined ? '' : d.def, '', '0', '5', '阿明,第二行', 'minecraft:stone,minecraft:dirt'];
      for (const v of values) {
        NBT_CASES.push({ ver, dk: d.k, t: d.t, v });
        api.setState('give', { item: 'minecraft:diamond_sword' }, {}, ver);
        const e = { v, ench: 'sharpness', lvl: '3',
          attrs: [{ t: 'minecraft:attack_damage', a: '10', o: 'add_value', s: 'mainhand' }] };
        const got = api.nbtVal(d, e);
        NBT_CASES[NBT_CASES.length - 1].expect = got;
      }
    }
  }
}

// 整组 NBT：单开每一项 / 全开
for (const [ver, defs] of nbtSets) {
  for (const tab of ['item', 'entity', 'block']) {
    const list = defs[tab] || [];
    if (!list.length) continue;
    for (const d of list) {
      for (const mode of ['obj', 'comp']) {
        const st = {};
        st[d.k] = { on: true, v: d.def === undefined ? '1' : d.def, ench: 'sharpness', lvl: '2',
          attrs: [{ t: 'minecraft:attack_damage', a: '10', o: 'add_value', s: 'mainhand' }] };
        NBT_CASES.push({ ver, mode, item: 'minecraft:diamond_sword', state: st,
          expect: api.nbtBuild(st, mode, 'minecraft:diamond_sword', ver) });
      }
    }
    const stAll = {};
    list.forEach(d => { stAll[d.k] = { on: true, v: d.def === undefined ? '1' : d.def,
      ench: 'sharpness', lvl: '2',
      attrs: [{ t: 'minecraft:attack_damage', a: '10', o: 'add_value', s: 'mainhand' }] }; });
    for (const mode of ['obj', 'comp']) {
      NBT_CASES.push({ ver, mode, item: 'minecraft:diamond_sword', state: stAll,
        expect: api.nbtBuild(stAll, mode, 'minecraft:diamond_sword', ver) });
      NBT_CASES.push({ ver, mode, item: 'minecraft:stone_shovel', state: stAll,
        expect: api.nbtBuild(stAll, mode, 'minecraft:stone_shovel', ver) });
    }
  }
}

// 用期望值补齐普通案例
for (const c of cases) {
  const r = runOne({ id: c.id, p: (c.ver === 'je' ? api.JE_CMDS : api.CMDS).find(x => x.id === c.id).p,
    tpl: (c.ver === 'je' ? api.JE_CMDS : api.CMDS).find(x => x.id === c.id).tpl },
    c.V, c.ADV, c.ver, c.ens);
  c.expect = r.cmd; c.expectExtra = r.extra;
}

fs.writeFileSync(process.argv[3], JSON.stringify({ cases, nbt: NBT_CASES }), 'utf8');
console.log('cases=' + cases.length + ' nbt=' + NBT_CASES.length +
  ' bytes=' + fs.statSync(process.argv[3]).size);

