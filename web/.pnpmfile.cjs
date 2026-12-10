/**
 * pnpm install hook: gives typescript-eslint the TypeScript 6 compiler API.
 *
 * The project compiles with TypeScript 7 (the native compiler), whose npm package
 * no longer exports the JavaScript compiler API that typescript-eslint's parser
 * calls (`require('typescript')`). typescript-eslint 8 supports TypeScript
 * ">=4.8.4 <6.1.0" through a peer dependency, so a peer would resolve to the
 * project's TypeScript 7. For the typescript-eslint packages (and ts-api-utils,
 * which they share) this hook replaces that peer with a regular dependency on
 * `@typescript/typescript6`, Microsoft's package of the TypeScript 6 API, under
 * the name `typescript`. Type checking and the build keep using TypeScript 7.
 *
 * Remove this file once typescript-eslint supports the TypeScript 7 API.
 */

'use strict';

const TYPESCRIPT6 = 'npm:@typescript/typescript6@6.0.2';

function usesTypeScript6(name) {
  return name === 'typescript-eslint' || name.startsWith('@typescript-eslint/') || name === 'ts-api-utils';
}

function readPackage(pkg) {
  if (usesTypeScript6(pkg.name) && pkg.peerDependencies && pkg.peerDependencies.typescript) {
    delete pkg.peerDependencies.typescript;
    if (pkg.peerDependenciesMeta) delete pkg.peerDependenciesMeta.typescript;
    pkg.dependencies = { ...pkg.dependencies, typescript: TYPESCRIPT6 };
  }
  return pkg;
}

module.exports = { hooks: { readPackage } };
