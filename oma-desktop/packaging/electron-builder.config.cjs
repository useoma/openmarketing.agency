'use strict';
const { execFileSync } = require('node:child_process');
const { existsSync, readFileSync } = require('node:fs');
const { join } = require('node:path');

const json = file => JSON.parse(readFileSync(file, 'utf8'));
const product = json(join(__dirname, 'product.json'));
// The app's own code after `npm run build` in it (src/build.mjs does both).
const app = process.env.OMA_DESKTOP_APP, version = process.env.OMA_DESKTOP_VERSION, payload = join(__dirname, 'build', 'payload');
const testKeys = process.env.OMA_DESKTOP_TEST_KEYS;
if (!app || !version) throw new Error('Start this with npm run build.');

/** @type {import('electron-builder').Configuration} */
module.exports = {
  appId: product.id,
  productName: product.name,
  copyright: product.company ? `Copyright © ${product.company}` : undefined,
  // A test build knows where its keys are on the one Mac it is for (src/build.mjs, --test-keys). It has none in it.
  extraMetadata: { version, ...(testKeys ? { testKeysFile: testKeys } : {}) },
  electronVersion: json(join(app, 'package.json')).devDependencies.electron,
  directories: { app, output: join(__dirname, 'build', 'dist') },
  files: ['package.json', 'dist/**', 'assets/**'],
  artifactName: `${product.name.replaceAll(' ', '-')}-\${version}-\${arch}${testKeys ? '-test' : ''}.\${ext}`,
  asar: true,
  npmRebuild: false,
  publish: null,
  // As a copy of the whole folder: electron-builder's own copy step leaves out files by name.
  afterPack: ({ appOutDir }) => {
    if (!existsSync(join(payload, 'payload.json'))) throw new Error('There is no payload. Start this with npm run build.');
    execFileSync('/bin/cp', ['-cRp', payload, join(appOutDir, `${product.name}.app`, 'Contents', 'Resources', 'payload')]);
  },
  mac: {
    target: [{ target: 'dmg', arch: ['arm64'] }],
    category: 'public.app-category.business',
    minimumSystemVersion: product.minimumMacOS,
    extendInfo: { LSRequiresNativeExecution: true },
    // "-" is a signature without a person or company behind it. Apple silicon runs nothing without at least that.
    // A Developer ID signature and Apple's check come later (README.md).
    identity: '-',
    hardenedRuntime: false,
    notarize: false,
    // The payload's programs keep the signatures they came with; src/audit.mjs checks each one.
    signIgnore: ['/Contents/Resources/payload/'],
  },
  dmg: {
    format: 'ULFO', // LZMA (ULMO) would make it 577 MB in place of 745, but the copy to Applications takes 89 seconds, not 30
    writeUpdateInfo: false,
    contents: [{ x: 150, y: 190, type: 'file' }, { x: 390, y: 190, type: 'link', path: '/Applications' }],
    window: { width: 540, height: 380 },
  },
};
