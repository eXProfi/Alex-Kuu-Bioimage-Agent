#!/usr/bin/env node
/**
 * Native catalog check for the Studio web client (docs/LOCALIZATION.md).
 *
 * Verifies that every catalog under src/locales parses as JSON, that all
 * catalogs share exactly the key set of the English base catalog, that every
 * value is a non-empty string and that interpolation placeholders
 * ({{name}}) match the English text key by key.
 *
 * Usage: node scripts/check-catalogs.mjs [localesDir]
 * Exit code 0 when all checks pass, 1 otherwise. No dependencies.
 */

import { readdirSync, readFileSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const BASE_LOCALE = 'en';
const REQUIRED_LOCALES = ['en', 'ru'];

const here = dirname(fileURLToPath(import.meta.url));
const localesDir = resolve(process.argv[2] ?? join(here, '..', 'src', 'locales'));

/** Flattens a nested catalog to dotted keys; non-string leaves are reported. */
function flatten(node, prefix, out, problems) {
  if (typeof node !== 'object' || node === null || Array.isArray(node)) {
    problems.push(`${prefix || '<root>'}: expected an object`);
    return;
  }
  for (const [key, value] of Object.entries(node)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === 'string') {
      out.set(path, value);
    } else if (typeof value === 'object' && value !== null && !Array.isArray(value)) {
      flatten(value, path, out, problems);
    } else {
      problems.push(`${path}: expected a string or an object, found ${Array.isArray(value) ? 'array' : typeof value}`);
    }
  }
}

function placeholders(text) {
  return [...text.matchAll(/\{\{\s*([\w.]+)\s*\}\}/g)].map((m) => m[1]).sort();
}

const files = readdirSync(localesDir).filter((f) => f.endsWith('.json'));
const problems = [];
const catalogs = new Map();

for (const locale of REQUIRED_LOCALES) {
  if (!files.includes(`${locale}.json`)) problems.push(`${locale}.json: required catalog is missing`);
}

for (const file of files) {
  const locale = basename(file, '.json');
  let parsed;
  try {
    parsed = JSON.parse(readFileSync(join(localesDir, file), 'utf8'));
  } catch (error) {
    problems.push(`${file}: does not parse (${error instanceof Error ? error.message : String(error)})`);
    continue;
  }
  const flat = new Map();
  const local = [];
  flatten(parsed, '', flat, local);
  problems.push(...local.map((p) => `${file}: ${p}`));
  for (const [key, value] of flat) {
    if (value.trim() === '') problems.push(`${file}: ${key} is empty`);
  }
  catalogs.set(locale, flat);
}

const base = catalogs.get(BASE_LOCALE);
if (base) {
  for (const [locale, flat] of catalogs) {
    if (locale === BASE_LOCALE) continue;
    for (const key of base.keys()) {
      if (!flat.has(key)) problems.push(`${locale}.json: missing key ${key}`);
    }
    for (const [key, value] of flat) {
      const reference = base.get(key);
      if (reference === undefined) {
        problems.push(`${locale}.json: extra key ${key}`);
        continue;
      }
      const expected = placeholders(reference).join(',');
      const actual = placeholders(value).join(',');
      if (expected !== actual) problems.push(`${locale}.json: ${key} placeholders {${actual}} differ from ${BASE_LOCALE} {${expected}}`);
    }
  }
}

if (problems.length > 0) {
  for (const p of problems) console.error(`check-catalogs: ${p}`);
  console.error(`check-catalogs: FAILED with ${problems.length} problem(s) in ${localesDir}`);
  process.exit(1);
}

const summary = [...catalogs].map(([locale, flat]) => `${locale}=${flat.size}`).join(' ');
console.log(`check-catalogs: OK (${summary} keys) in ${localesDir}`);
