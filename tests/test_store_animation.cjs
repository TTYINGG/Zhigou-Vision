const assert = require('node:assert/strict');
const StoreModel = require('../wxapp/utils/store-model');
let nextId = 0;
const frames = new Map();
const host = {
  requestAnimationFrame(callback) { const id = nextId++; frames.set(id, callback); return id; },
  cancelAnimationFrame(id) { frames.delete(id); },
};
function tick(time) {
  const queued = [...frames.values()];
  frames.clear();
  queued.forEach(callback => callback(time));
}
const model = new StoreModel({}, 640, 480);
let draws = 0;
model.draw = () => draws++;
model.startAnimation(host);
model.stopAnimation();
assert.equal(frames.size, 0, 'frame ID zero is cancelled');
model.startAnimation(host);
tick(0);
assert.equal(draws, 0, 'no animation redraw without a selection');
model.shelfId = 'target';
tick(16);
assert.equal(draws, 1);
tick(32);
assert.equal(draws, 1, 'redraws are throttled');
tick(96);
assert.equal(draws, 2);
model.startAnimation(host);
assert.equal(frames.size, 1, 'restarting does not duplicate animation loops');
model.stopAnimation();
assert.equal(frames.size, 0, 'leaving the page cancels the scheduled frame');
assert.equal(model.animationHost, null);
console.log('Animation frame scheduling, throttling, restart and cleanup passed');
