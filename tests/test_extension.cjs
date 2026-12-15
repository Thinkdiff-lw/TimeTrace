const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const listeners = {};
const event = name => ({addListener(fn) {listeners[name] = fn;}});
let focused = {focused:true, tabs:[{active:true, url:'https://front.test', title:'Front'}]};
let rejectFetch = false;
const reports = [];
const context = {
  navigator:{userAgent:'Chrome/130'}, AbortSignal,
  chrome:{
    windows:{getLastFocused:async () => structuredClone(focused), onFocusChanged:event('focus'), onRemoved:event('windowRemoved')},
    tabs:{onActivated:event('activated'), onUpdated:event('updated'), onRemoved:event('removed')},
    alarms:{create:async () => {}, onAlarm:event('alarm')},
    runtime:{onStartup:event('startup'), onInstalled:event('installed')},
  },
  fetch:async (_url, options) => {
    if (rejectFetch) throw new Error('offline');
    reports.push(JSON.parse(options.body));
    return {ok:true};
  },
};
vm.createContext(context);
vm.runInContext(fs.readFileSync('extension/background.js','utf8'),context);
const settle = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  await settle();
  assert.equal(reports.at(-1).url,'https://front.test');
  listeners.updated(2,{title:'Background'},{active:true,url:'https://background.test'});
  await settle();
  assert.equal(reports.at(-1).url,'https://front.test');
  focused.focused = false;
  listeners.focus(-1);
  await settle();
  assert.equal(reports.at(-1).focused,false);
  assert.equal(reports.at(-1).url,'');
  focused.focused = true;
  focused.tabs[0].url='https://new.test';
  rejectFetch=true;
  listeners.activated();
  await settle();
  rejectFetch=false;
  listeners.alarm({name:'timetrace-heartbeat'});
  await settle();
  assert.equal(reports.at(-1).url,'https://new.test');
  let release;
  context.chrome.windows.getLastFocused = () => new Promise(resolve => {release=resolve;});
  listeners.activated();
  listeners.focus(3);
  context.chrome.windows.getLastFocused = async () => ({focused:true,tabs:[{active:true,url:'https://latest.test'}]});
  release({focused:true,tabs:[{active:true,url:'https://stale.test'}]});
  await settle();
  assert.equal(reports.at(-1).url,'https://latest.test');
  assert.equal(reports.some(r => r.url==='https://stale.test'),false);
  console.log('Extension: 5 scenarios passed (focus, background update, blur, reconnect, stale query).');
})().catch(error => {console.error(error); process.exitCode=1;});
