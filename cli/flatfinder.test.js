import { expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { parseArgs, parseFeet, parsePrice, search } from './flatfinder.mjs';

it('reads feet and prices', () => {
  expect(parseFeet("11'3")).toBe(11.25);
  expect(parseFeet('11.25')).toBe(11.25);
  expect(parsePrice('3cr')).toBe(3e7);
  expect(parsePrice('90L')).toBe(9e6);
});

it('defaults to the combined Ahmedabad-Gandhinagar region', () => {
  expect(parseArgs([]).city).toBe('ahmedabad-gandhinagar');
});

it('provides data assets for every configured city', () => {
  const cities = JSON.parse(readFileSync(new URL('../web/public/data/cities.json', import.meta.url)));
  expect(Object.keys(cities).sort()).toEqual(['ahmedabad-gandhinagar']);
  for (const id of Object.keys(cities)) {
    expect(() => JSON.parse(readFileSync(new URL(`../web/public/data/${id}.json`, import.meta.url)))).not.toThrow();
    expect(() => JSON.parse(readFileSync(new URL(`../web/public/data/${id}-shapes.geojson`, import.meta.url)))).not.toThrow();
  }
});

it('filters and ranks societies with room sizes and amenities', () => {
  const sampleCity = {
    societies: [
      { id: 'a', name: 'Matching Heights', kind: 'apartment', amenities: ['Squash Court'], unit_types: [{ bhk: 3, super_sqft: 1850, bedrooms: [[11.5, 13.0], [12.0, 14.0], [13.0, 15.0]], rooms_complete: true }], prices: {} },
      { id: 'b', name: 'Likely Residency', kind: 'apartment', amenities: ['Squash Court'], unit_types: [{ bhk: 3, super_sqft: 1750, bedrooms: [[11.5, 13.0]], rooms_complete: false }], prices: {} },
      { id: 'c', name: 'Small Rooms', kind: 'apartment', amenities: ['Squash Court'], unit_types: [{ bhk: 3, super_sqft: 1850, bedrooms: [[10.0, 11.0]], rooms_complete: true }], prices: {} },
    ],
  };
  const o = parseArgs(['--bhk', '2,3,4', '--min-bedroom', "11'3x12'3", '--min-sqft', '1620', '--amenity', 'squash', '--likely']);
  const names = search(sampleCity, o).map((r) => r.s.name);
  expect(names).toContain('Matching Heights');
  expect(names).toContain('Likely Residency');
  expect(names).not.toContain('Small Rooms');
});

it('searches the built Ahmedabad-Gandhinagar dataset across both cities', () => {
  const city = JSON.parse(readFileSync(new URL('../web/public/data/ahmedabad-gandhinagar.json', import.meta.url)));
  expect(city.city.id).toBe('ahmedabad-gandhinagar');
  expect(city.societies.length).toBeGreaterThan(500);
  const o = parseArgs(['--bhk', '2,3,4', '--min-bedroom', "11'3x12'3", '--min-sqft', '1620', '--amenity', 'pool', '--likely']);
  const hits = search(city, o);
  expect(hits.length).toBeGreaterThan(20);
  expect(hits.some((r) => r.s.lat > 23.14)).toBe(true);   // Gandhinagar / corridor
  expect(hits.some((r) => r.s.lat <= 23.14)).toBe(true);  // Ahmedabad
});

it('reads monthly rent', () => {
  expect(parsePrice('80k')).toBe(80000);
  expect(parseArgs(['--max-rent', '80k']).crit).toMatchObject({ mode: 'rent', maxRent: 80000 });
});
