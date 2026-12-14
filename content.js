(() => {
  function snapshot() {
    const heading = document.querySelector('h1');
    const product = /pok[eé]mon/i.test(heading?.innerText || '');
    const root = document.querySelector('main, [role="main"]') || document.body;
    // Exclude recommendation sections after Product Details where possible.
    const full = root.innerText || '';
    const text = product ? full.split(/Product Details\s*\n/)[0] : full;
    const buttons = [...root.querySelectorAll('button, input[type="submit"], [role="button"]')];
    const buy = buttons.some(b => /^add to cart$/i.test((b.innerText || b.value || b.getAttribute('aria-label') || '').trim()) && !b.disabled && b.getAttribute('aria-disabled') !== 'true' && b.getClientRects().length > 0 && getComputedStyle(b).visibility !== 'hidden');
    return {state: classifyCostco({text,title:document.title,url:location.href,product,buy})};
  }
  function report() { chrome.runtime.sendMessage({type:'observation', ...snapshot()}).catch(()=>{}); }
  chrome.runtime.onMessage.addListener((m,_,reply) => {if(m.type === 'inspect') {const s=snapshot(); reply(s); report();}});
  // Observe page transitions, including a queue becoming ready without a navigation.
  setTimeout(report, 5000);
  setInterval(report, 10000);
})();
