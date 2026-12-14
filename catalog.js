export const catalog = [
  ['4201063569','30th Celebration · Ultra-Premium Collection, 2-pack Day & Night Bundle','https://www.costco.com/pokmon-tcg-30th-celebration-ultra-premium-collection-2-pack-day--night-bundle.product.4201063569.html'],
  ['2007495','Ascended Heroes · Mini Tins + Promo Cards, 2-pack','4201046749'],
  ['2007497','30th Celebration · Elite Trainer Box + Booster Bundle, 2-pack','2007497'],
  ['2007493','Perfect Order · Elite Trainer Box + Booster Bundle, 2-pack','2007493'],
  ['1839128','Paldean Fates · 5 Mini Tins + 4 Promo Cards','4000297876'],
  ['1839130','Scarlet & Violet 151 · 5 Mini Tins','1839130'],
  ['1901714','Paldea Partners · 3 Tins','4000352232'],
  ['2351575','Galar Powers · 5 Mini Tins + 4 Promo Cards','4000092045'],
  ['2351568','Galar Pals · 5 Mini Tins + 4 Promo Cards','4000092043'],
  ['2351582','Sinnoh Stars · 5 Mini Tins + 4 Promo Cards','2351582'],
  ['4540887','Collector’s Chest + Poké Ball + Premier Ball + Eevee Promos','100791445'],
  ['3540887','Collector’s Chest + Great Ball + Ultra Ball + Eevee Promos','100791463'],
  ['1458465','Poké Ball · Ultra Dive Set, 3-pack','100681054'],
  ['2351599','V Tins · Pikachu, Eternatus, Eevee & Tyranitar, 4-pack','4000037780'],
  ['2272703','Collector’s Edition · Purple Tins, 3-pack','100507897'],
  ['1739847','Scarlet & Violet · Miraidon & Koraidon V-Tin + Window Tin','4000255266'],
  ['2351667','Evolving Skies · Elite Trainer Box + Vaporeon Window Tin','100983804']
].map(([id,name,path]) => ({id,name,url:path.startsWith('https://')?path:`https://www.costco.com/p/-/${path}`}));
