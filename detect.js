// Shared by the browser and fixture tests. Never infer stock from missing sold-out text.
globalThis.classifyCostco = ({text='', title='', url='', product=false, buy=false}) => {
  const top = `${title}\n${text.slice(0, 9000)}`;
  const host = new URL(url).hostname;
  if (/captcha|verify (that )?you are human|access denied|unusual traffic|pardon our interruption|robot check/i.test(top)) return 'blocked';
  if (/waiting room|you are (now )?in (the |a )?(virtual )?(queue|line)|your (queue|place in line)|estimated wait(ing)? time|queue will open|sale (has not|hasn.t) started/i.test(top) || host === 'wr.costco.com' || /\.queue-it\.net$/i.test(host)) return 'queue';
  if (/page (was )?not found|product (is )?no longer available|product not found|item not found/i.test(top)) return 'removed';
  if (!product) return 'unknown';
  // Conflicting availability signals require inspection instead of a stock alert.
  if (/\b(unavailable|out of stock|sold out)\b/i.test(text)) return 'unavailable';
  return buy ? 'available' : 'unknown';
};
