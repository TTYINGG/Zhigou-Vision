// UI lifetime only. This never determines task, cart or solver business state.
export function createPageWork(context) {
  let generation = 0, active = true;
  const reads = new Map(), writes = new Map();
  const capture = () => ({ generation, context: context() });
  const current = ticket => active && ticket.generation === generation && ticket.context === context();
  return {
    capture, current,
    invalidate() { generation++; reads.clear(); },
    dispose() { active = false; generation++; reads.clear(); },
    async read(key, request, apply) {
      if (!active) return;
      const ticket = capture(), marker = Symbol(key);
      reads.set(key, marker);
      try {
        const value = await request();
        if (current(ticket) && reads.get(key) === marker) return apply(value);
      } catch (error) {
        if (current(ticket) && reads.get(key) === marker) throw error;
      } finally {
        if (reads.get(key) === marker) reads.delete(key);
      }
    },
    // Drop repeat clicks while the first write is in flight. No automatic retry:
    // persisted idempotency and ambiguous outcomes must follow the API contract.
    write(key, request, apply) {
      if (!active || writes.has(key)) return Promise.resolve();
      const ticket = capture();
      const work = Promise.resolve().then(async () => {
        if (!current(ticket)) return;
        try {
          const value = await request();
          if (current(ticket)) return apply(value);
        } catch (error) {
          if (current(ticket)) throw error;
        }
      }).finally(() => { if (writes.get(key) === work) writes.delete(key); });
      writes.set(key, work);
      return work;
    },
  };
}
