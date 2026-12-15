import {catalog} from '../catalog.js';
import {readFileSync,writeFileSync} from 'node:fs';
const target=JSON.parse(readFileSync(new URL('../target-catalog.json',import.meta.url)));
const costcoIds = new Set(['4201053980', '4201063569', '2007495']);
const products = [
  ...catalog.filter(p => costcoIds.has(p.id)).map(p => ({...p, retailer: 'Costco'})),
  ...target.products.map(p => ({...p, retailer: 'Target', knownEvent: Boolean(p.userReportedDrawingDate)})),
];
writeFileSync(new URL('./catalog.json', import.meta.url), JSON.stringify({
  intervalSeconds: 300,
  costcoDiscoveryEnabled: false,
  costcoReportTriggeredOnly: true,
  costcoVerifyReports: false,
  costcoAllRestockdProducts: true,
  costcoItemDelaySeconds: 10,
  targetDiscoveryIntervalSeconds: 600,
  discoveryUrls: target.discoveryUrls,
  walmartDrawHub: 'https://www.walmart.com/shop/collectibles/draw',
  products,
}, null, 2) + '\n');
