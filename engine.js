// One tick represents one second. Each worker has a FIFO of arrival times.
class Lab {
  constructor() {
    this.time = 0;
    this.rate = 24;
    this.limit = 16;
    this.workers = [1,2,3].map(id => ({id, slots:this.limit, queue:[], served:0}));
    this.events = [];
    this.samples = [];
    this.transition('Monitoring', 'All replicas match the declared capacity.');
  }

  transition(phase, message) {
    this.phase = phase;
    this.events.unshift({time:this.time, phase, message});
  }

  inject(kind) {
    if (this.phase !== 'Monitoring') return false;
    if (kind === 'surge') this.rate = 60;
    else if (kind === 'drift') this.workers[2].slots = 2;
    else if (kind === 'mixed') {
      this.rate = 42;
      this.workers[2].slots = 2;
    } else return false;
    this.start = this.time;
    this.transition('Observing', 'Disturbance injected. Sampling three consecutive windows.');
    return true;
  }

  tick() {
    const now = ++this.time;
    const waits = [];
    for (let i=0; i<this.rate; i++) {
      this.workers[i % this.workers.length].queue.push(now);
    }
    for (const w of this.workers) {
      const done = w.queue.splice(0,w.slots);
      w.served = done.length;
      waits.push(...done.map(arrival => now-arrival));
    }
    waits.sort((a,b)=>a-b);
    const backlog = this.workers.reduce((sum,w)=>sum+w.queue.length,0);
    const sample = {time:now, backlog, rate:this.rate, served:waits.length,
      p95:waits.length ? waits[Math.ceil(.95*waits.length)-1] : null};
    this.samples.push(sample);
    if (this.samples.length > 90) this.samples.shift();
    this.evaluate(sample);
    return sample;
  }

  evaluate(sample) {
    const {time,backlog,p95} = sample;
    if (this.phase === 'Observing') {
      if (time-this.start < 3 || !this.samples.slice(-3).every(s=>s.backlog>0)) return;
      const changed = this.workers.filter(w=>w.slots!==this.limit);
      if (changed.length!==1 || !changed[0].queue.length) {
        this.transition('Review', this.rate>this.limit*this.workers.length
          ? 'Demand exceeds fleet capacity. Review admission limits or add capacity.'
          : 'No single configuration change explains the queue. Inspect manually.');
        return;
      }
      this.target = changed[0];
      this.previous = this.target.slots;
      this.transition('Drift detected', 'Replica '+this.target.id+' serves '+this.previous+
        ' requests/s instead of '+this.limit+'. Checking spare capacity.');
    } else if (this.phase==='Drift detected') {
      const peers = this.workers.filter(w=>w!==this.target);
      if (this.target.slots!==this.previous || peers.some(w=>w.slots!==this.limit || w.queue.length)
          || peers.reduce((n,w)=>n+w.slots,0)<this.rate) {
        this.transition('Review','Peers cannot safely take over or configuration changed. No write performed.');
        return;
      }
      this.target.slots = this.limit;
      this.clean = 0;
      this.applied = time;
      this.transition('Verifying','Restored declared capacity. Checking queue depth and completed requests.');
    } else if (this.phase==='Verifying') {
      this.clean = !backlog && p95===0 && this.workers.every(w=>w.slots===this.limit)
        ? this.clean+1 : 0;
      if (this.clean>=3) this.transition('Recovered','Three clean windows. Verified in '+(time-this.start)+' simulated seconds from injection.');
      else if (time-this.applied>=15) this.transition('Review','Verification timed out. Further writes blocked.');
    }
  }
}
if (typeof module !== 'undefined') module.exports = Lab;
