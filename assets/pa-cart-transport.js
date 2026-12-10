/* Shared cart transport for Pal Antojo custom controls. No advertising tags or purchase events. */
(() => {
  'use strict';
  const root = window.Shopify?.routes?.root || '/';
  let EventClass;
  import('@shopify/events').then(m => { EventClass = m.CartLinesUpdateEvent; }).catch(() => {});
  async function request(path, data) {
    const isForm = data instanceof FormData;
    const response = await fetch(root + path, {
      method: data ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store',
      headers: { Accept: 'application/json', ...(data && !isForm ? {'Content-Type':'application/json'} : {}) },
      ...(data ? {body: isForm ? data : JSON.stringify(data)} : {})
    });
    const result = await response.json();
    if (!response.ok || result.errors || (result.status && result.status >= 400)) {
      const message = result.description || result.message || result.errors;
      throw new Error(typeof message === 'string' ? message : 'Unable to update your bag.');
    }
    return result;
  }
  function publish(cart) {
    if (!Number.isFinite(cart?.item_count)) return;
    document.querySelectorAll('#cart-count').forEach(el => { el.textContent = String(cart.item_count); });
    document.dispatchEvent(new CustomEvent('pa:cart-synced', {detail: cart}));
  }
  async function mutate({path, data, action, lines, source}) {
    let deferred;
    try {
      if (EventClass) {
        deferred = EventClass.createPromise();
        deferred.promise.catch(() => {});
        document.dispatchEvent(new EventClass({action, context: action === 'add' ? 'product' : 'cart', lines, promise: deferred.promise}));
      }
    } catch (e) { deferred?.reject(e); deferred = undefined; }
    let response;
    try { response = await request(path, data); }
    catch (e) {
      deferred?.reject(e);
      try { publish(await request('cart.js')); } catch {}
      throw e;
    }
    // Do not repeat a successful POST if the subsequent cart read fails.
    let cart = path === 'cart/change.js' && Array.isArray(response.items) ? response : null;
    if (!cart) {
      for (let i = 0; i < 2 && !cart; i++) {
        try { cart = await request('cart.js'); } catch {}
      }
    }
    if (cart) {
      publish(cart);
      if (deferred) {
        try { deferred.resolve({cart: EventClass.createCartFromAjaxResponse(cart), detail: {items: cart.items, itemCount: cart.item_count, source, sections: response.sections, didError: false}}); }
        catch (e) { deferred.reject(e); }
      }
    } else {
      deferred?.reject(new Error('Cart updated but refresh unavailable'));
      document.dispatchEvent(new CustomEvent('pa:cart-refresh-needed'));
    }
    return cart;
  }
  window.PalCart = {request, mutate, publish};
})();
