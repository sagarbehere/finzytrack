// S1030 (BL-1075): on CI's Linux WebKit a table still drew the rows of its old place two frames after a script had
// scrolled its region (the trace CI kept: at scrollTop 900 the blocks drawn for the top): the scroll event reached the
// page's listeners late. This init script holds every `scroll` listener's call back by `ms`, so the specs that scroll a
// table by script meet that runner's timing on every runner.
export const lateScrollEvents = (ms: number): string => `(() => {
  const add = EventTarget.prototype.addEventListener
  const remove = EventTarget.prototype.removeEventListener
  const held = new WeakMap()
  EventTarget.prototype.addEventListener = function (type, listener, options) {
    if (type !== 'scroll' || typeof listener !== 'function') return add.call(this, type, listener, options)
    const wrapped = function (event) {
      setTimeout(() => listener.call(this, event), ${String(ms)})
    }
    held.set(listener, wrapped)
    return add.call(this, type, wrapped, options)
  }
  EventTarget.prototype.removeEventListener = function (type, listener, options) {
    return remove.call(this, type, (type === 'scroll' && held.get(listener)) || listener, options)
  }
})()`
