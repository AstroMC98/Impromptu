// What moves on the desktop stage besides the hosts: the call-in that travels from the
// panel to the desk and comes back answered, the presence chip, the transcript following
// the voice. Stub until W2 lands (docs/plans/demo-upgrades.md). The studio calls frame(pos)
// every animation frame, onEvent(e) for every store event, destroy() on leave.
export function mountStageFx(el, ctl, regions) {
  return { frame(pos) {}, onEvent(e) {}, destroy() {} };
}
