// A direct link is the fallback when the cart was opened in a new tab.
(() => {
  const back = document.getElementById('cart-back');
  try {
    const previous = new URL(document.referrer);
    if (previous.origin === location.origin && previous.pathname !== '/' && !previous.pathname.startsWith('/login')) {
      back.href = previous.pathname + previous.search;
      back.textContent = '← 返回上级页面';
    }
  } catch (_) { /* No referrer: keep the guide link. */ }
})();
