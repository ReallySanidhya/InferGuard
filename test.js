const test = require('node:test');
const assert = require('node:assert/strict');
const Lab = require('./engine');
function run(kind,steps) {
  const lab = new Lab();
  if (kind) lab.inject(kind);
  for (let i=0;i<steps;i++) lab.tick();
  return lab;
}
test('steady state has no backlog',()=>{
  const lab = run(null,120);
  assert.equal(lab.samples.length,90);
  assert.ok(lab.samples.every(s=>s.served===24 && !s.backlog));
});
test('diagnosis waits for evidence and repair waits for the guard',()=>{
  const lab=run('drift',2);
  assert.equal(lab.phase,'Observing');
  assert.equal(lab.tick().backlog,18);
  assert.equal(lab.phase,'Drift detected');
  assert.equal(lab.workers[2].slots,2);
  lab.tick();
  assert.equal(lab.phase,'Verifying');
  assert.equal(lab.workers[2].slots,16);
});
test('recovery requires sustained health',()=>{
  const lab=run('drift',9);
  assert.equal(lab.phase,'Verifying');
  lab.tick();
  assert.equal(lab.phase,'Recovered');
  assert.equal(lab.events.length,5);
});
test('surge leaves configuration untouched',()=>{
  const lab=run('surge',6);
  assert.equal(lab.phase,'Review');
  assert.deepEqual(lab.workers.map(w=>w.slots),[16,16,16]);
});
test('insufficient failover capacity blocks repair',()=>{
  const lab=run('mixed',6);
  assert.equal(lab.phase,'Review');
  assert.equal(lab.target.slots,2);
});
test('concurrent change invalidates plan',()=>{
  const lab=run('drift',3);
  lab.target.slots=5;
  lab.tick();
  assert.equal(lab.phase,'Review');
  assert.equal(lab.target.slots,5);
});
test('persistent overload prevents false recovery',()=>{
  const lab=run('drift',4);
  lab.rate=60;
  for(let i=0;i<15;i++) lab.tick();
  assert.equal(lab.phase,'Review');
});
test('requests are conserved and duplicate injections rejected',()=>{
  const lab=run('drift',12);
  assert.equal(lab.inject('surge'),false);
  let pending=0;
  for (const s of lab.samples) {
    pending+=s.rate-s.served;
    assert.equal(pending,s.backlog);
  }
});
