"""Deterministic animation clocks: cadence, elapsed time, RAF id zero, budget."""
from pathlib import Path
import subprocess

MODULE = Path(__file__).resolve().parents[1] / 'src/main/resources/static/atmosphere.js'


def test_scheduler_tracks_60_and_120hz_without_changing_simulation_speed():
    program = r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync(process.argv[1],'utf8').replace('  window.FolioAtmosphere = Object.freeze', '  window.__clock={tick,setup(scene){installed=true;scenes.set({},scene);},schedule,cancelFrame};\n  window.FolioAtmosphere = Object.freeze');
for(const hz of [60,120]) {
  let next=0,pending=new Map(),draws=0,simulation=0;
  const media={matches:false,addEventListener(){},removeEventListener(){}};
  const c={window:{matchMedia:()=>media},document:{readyState:'complete',hidden:false,getElementById:()=>null},
    localStorage:{getItem:()=>null,setItem(){}},performance:{now:()=>0},setTimeout,clearTimeout,
    requestAnimationFrame:fn=>{const id=next++;pending.set(id,fn);return id;},cancelAnimationFrame:id=>pending.delete(id)};
  vm.runInNewContext(src,c);
  c.window.__clock.setup({active:()=>true,exposed:()=>true,paint:(t,dt)=>{draws++;simulation+=dt;},sync(){}});
  c.window.__clock.schedule();c.window.__clock.schedule();
  assert.equal(pending.size,1,'RAF id 0 must not create a duplicate loop');
  const run=time=>{const jobs=[...pending.values()];pending.clear();jobs.forEach(fn=>fn(time));};
  run(0);for(let i=1;i<=hz*2;i++)run(i*1000/hz);
  assert(draws>=hz*2,'each display frame must draw at '+hz+'hz, got '+draws);
  assert(Math.abs(simulation-2)<.025,'clock speed changed: '+simulation);
  c.window.__clock.cancelFrame();assert.equal(pending.size,0);
}
"""
    subprocess.run(['node', '-e', program, str(MODULE)], check=True, capture_output=True, text=True)


def test_slow_draws_reduce_detail_without_dropping_cadence_or_running_hidden():
    program = r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync(process.argv[1],'utf8').replace('  window.FolioAtmosphere = Object.freeze', '  window.__clock={setup(scene){installed=true;scenes.set({},scene);},schedule,cancelFrame};\n  window.FolioAtmosphere = Object.freeze');
let id=0,jobs=new Map(),draws=0,now=0,cost=12,simulation=0;
const m={matches:false,addEventListener(){},removeEventListener(){}};
const c={window:{matchMedia:()=>m},document:{readyState:'complete',hidden:false,getElementById:()=>null},localStorage:{getItem:()=>null,setItem(){}},
performance:{now:()=>{now+=cost;return now;}},setTimeout,clearTimeout,requestAnimationFrame:fn=>{jobs.set(id,fn);return id++;},cancelAnimationFrame:key=>jobs.delete(key)};
vm.runInNewContext(src,c);
c.window.__clock.setup({active:()=>true,exposed:()=>true,paint:(t,dt)=>{draws++;simulation+=dt;},sync(){}});
const run=t=>{const pending=[...jobs.values()];jobs.clear();pending.forEach(fn=>fn(t));};
c.window.__clock.schedule();
for(let i=0;i<70;i++)run(i*1000/60);
assert.equal(c.window.FolioAtmosphere.getState().quality,0,'slow drawing must lower detail');
assert.equal(draws,70,'quality scaling must preserve cadence');
assert(Math.abs(simulation-69/60)<.001);
c.document.hidden=true;run(1200);assert.equal(jobs.size,0);const stopped=draws;
c.document.hidden=false;c.window.__clock.schedule();run(200000);
assert.equal(draws,stopped+1);assert(simulation<1.2,'resume must not jump across hidden time');
c.window.__clock.cancelFrame();assert.equal(jobs.size,0);
"""
    subprocess.run(['node','-e',program,str(MODULE)],check=True,capture_output=True,text=True)
