/* Keep the shared header and custom shopping controls synchronized with native cart changes. */
import { StandardEvents } from '@shopify/events';
let revision = 0;
const refresh = async () => {
  const id = ++revision;
  try {
    const response = await fetch((window.Shopify?.routes?.root || '/') + 'cart.js', {cache:'no-store', credentials:'same-origin'});
    if (!response.ok) return;
    const cart = await response.json();
    if (id !== revision || !Number.isFinite(cart.item_count)) return;
    if (window.PalCart) window.PalCart.publish(cart);
    else document.querySelectorAll('#cart-count').forEach(el => {el.textContent=String(cart.item_count);});
  } catch {}
};
document.addEventListener('pa:cart-synced', () => {revision++;});
document.addEventListener(StandardEvents.cartLinesUpdate, event => {
  if (event.promise) event.promise.then(({detail} = {}) => {
    // Custom transport already published the authoritative result.
    if (!String(detail?.source || '').startsWith('pa-')) refresh();
  }).catch(refresh);
  else refresh();
});
document.addEventListener('pa:cart-refresh-needed', refresh);
window.addEventListener('pageshow', refresh);
document.addEventListener('visibilitychange', () => {if (!document.hidden) refresh();});
refresh();
