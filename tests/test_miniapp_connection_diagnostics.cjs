const assert = require('node:assert/strict');
const api = require('../wxapp/utils/api');
let page;
const storage = {apiBaseUrl: 'http://192.168.1.8:8000'};
global.getApp = () => ({globalData: {}});
global.wx = {
  getStorageSync: key => storage[key] || '',
  setStorageSync: (key, value) => { storage[key] = value; },
  removeStorageSync: key => { delete storage[key]; },
  showToast: () => {},
};
global.Page = value => { page = value; };
require('../wxapp/pages/settings/index.js');
page.data = {...page.data};
page.setData = values => Object.assign(page.data, values);
const health = {ok: true, server: {build_id: 'test'}, hardware: {
  serial_reader: {enabled: true, active_port: 'COM5'},
  device: {connected: true, wifi_connected: false},
  camera: {available: true, stale: false, width: 320, height: 240, byte_size: 8192, fps: 1.5},
  video: {connected: false, available: false, stage: 'disconnected'},
}};
const calls = [];
api.request = async path => { calls.push(path); return path === '/api/health' ? health : {user: null}; };
async function main() {
  page.onShow();
  await new Promise(setImmediate);
  assert.equal(page.data.deviceStatusText, '已连接');
  assert.equal(page.data.portText, 'COM5');
  assert.equal(page.data.resolutionText, '320 × 240');
  assert.match(page.data.videoStageText, /USB/);
  assert.equal(page.data.needsLogin, true);
  assert.equal(calls.includes('/api/state'), false);
  assert.equal(calls.includes('/api/video/status'), false);
  health.hardware.video = {connected: false, available: true, stale: true, width: 640, height: 480, stage: 'disconnected'};
  page.testConnection();
  await new Promise(setImmediate);
  assert.equal(page.data.resolutionText, '320 × 240');
  assert.equal(page.data.resultOk, true);
  console.log('Guest diagnostics show live USB independently of WiFi and require login for shopping');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
