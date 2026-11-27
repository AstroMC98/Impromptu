// Keyboard: a view registers the keys it answers (keys.scope), "?" shows what's in force.
// Stub until W3 lands (docs/plans/demo-upgrades.md): nothing is bound yet.

/** Register a view's bindings. `map` is { key: actionName }; the action is run by clicking
 *  the matching [data-action] in `root` (so the view's existing handlers do the work).
 *  Returns a function that removes the scope. */
export const keys = {
  scope(name, map, root) {
    return () => {};
  },
  help() {},
};

/** Called once at start-up (main.js). */
export function initKeys() {}
