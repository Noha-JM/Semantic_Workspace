import { qs } from '@adapter/path.js';
export function internalMiddleware(): (_c: unknown, _n: unknown) => void {
  return () => { qs(new URL('http://x/')); };
}
