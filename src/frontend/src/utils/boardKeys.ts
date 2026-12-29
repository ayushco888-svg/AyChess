/**
 * Shared keyboard helper for board preview navigation.
 * Left/Right arrow keys step to the previous/next move.
 */

/** Return -1 for left arrow, 1 for right arrow, 0 for any other key. */
export function arrowDirection(event: KeyboardEvent): -1 | 0 | 1 {
  if (event.altKey || event.ctrlKey || event.metaKey) return 0;
  const target = event.target as HTMLElement | null;
  if (target) {
    const tag = target.tagName;
    if (tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) return 0;
    if (tag === 'INPUT') {
      const type = (target as HTMLInputElement).type;
      const textLike = ['text', 'password', 'search', 'email', 'number', 'url', 'tel', 'date', 'time'];
      if (textLike.includes(type)) return 0;
    }
  }
  const key = event.key || '';
  const code = event.code || '';
  if (key === 'ArrowRight' || code === 'ArrowRight') return 1;
  if (key === 'ArrowLeft' || code === 'ArrowLeft') return -1;
  return 0;
}

/**
 * Listen for left/right arrow keys at the window capture phase, so the keys
 * still work when a button or the board has focus. Returns the cleanup function.
 */
export function onArrowKey(handler: (direction: -1 | 1) => void): () => void {
  const listener = (event: KeyboardEvent) => {
    const direction = arrowDirection(event);
    if (!direction) return;
    event.preventDefault();
    event.stopPropagation();
    handler(direction);
  };
  window.addEventListener('keydown', listener, true);
  return () => window.removeEventListener('keydown', listener, true);
}
