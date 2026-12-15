import {catalog} from '../catalog.js';
import {readFileSync,writeFileSync} from 'node:fs';
const target=JSON.parse(readFileSync(new URL('../target-catalog.json',import.meta.url)));
const products=[...catalog.map(p=>({...p,retailer:'Costco',knownEvent:p.id==='2007493'})),...target.products.map(p=>({...p,retailer:'Target',knownEvent:Boolean(p.userReportedDrawingDate)}))];
writeFileSync(new URL('./catalog.json',import.meta.url),JSON.stringify({intervalSeconds:300,targetDiscoveryIntervalSeconds:900,discoveryUrls:target.discoveryUrls,walmartDrawHub:'https://www.walmart.com/shop/collectibles/draw',products},null,2)+'\n');
