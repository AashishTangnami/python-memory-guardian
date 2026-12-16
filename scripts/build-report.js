/**
 * Build the report page of the pip package: src/python/memory_guardian/report_page.html.
 *
 *   node scripts/build-report.js           write the file (npm run build:report)
 *   node scripts/build-report.js --check   exit 1 when the file is not what the sources give
 *
 * The page is the one the extension shows (src/typescript/report/webview.ts). Around it go the parts
 * that VS Code gives a webview: colours for the `--vscode-*` variables, and the extension host, here
 * src/typescript/report/standalone.ts bundled for a browser. `pmg report --html` (report.py) fills the
 * two placeholders: the nonce of the content security policy, and the profile as JSON.
 *
 * The file is committed, so `pip install` from a checkout and the source package need no Node. A test
 * (tests/client/test_report_standalone.js) runs the check, so a change of the report sources without
 * a new build fails.
 */
const fs = require('fs');
const path = require('path');
const esbuild = require('esbuild');

const root = path.join(__dirname, '..');
const target = path.join(root, 'src', 'python', 'memory_guardian', 'report_page.html');
const NONCE = '__PMG_NONCE__', DATA = '__PMG_DATA__';

// One value for each `--vscode-*` variable that webview.ts uses, for a light and a dark browser.
const light = {
  'font-family': 'system-ui,-apple-system,"Segoe UI",Roboto,sans-serif', foreground: '#1f2328', 'editor-background': '#ffffff',
  descriptionForeground: '#59636e', 'input-foreground': '#1f2328', 'input-background': '#f6f8fa', 'input-border': '#d1d9e0',
  'panel-border': '#d1d9e0', focusBorder: '#0969da', 'button-background': '#0969da', 'button-foreground': '#ffffff',
  'editorWarning-foreground': '#9a6700', 'editorWidget-background': '#f6f8fa', errorForeground: '#d1242f',
  'charts-blue': '#0969da', 'charts-orange': '#bc4c00', 'charts-green': '#1a7f37', 'charts-purple': '#8250df',
  'editor-selectionBackground': 'rgba(9,105,218,.2)', 'list-activeSelectionBackground': 'rgba(9,105,218,.15)',
};
const dark = {
  foreground: '#d1d7e0', 'editor-background': '#0d1117', descriptionForeground: '#9198a1', 'input-foreground': '#d1d7e0',
  'input-background': '#151b23', 'input-border': '#3d444d', 'panel-border': '#3d444d', focusBorder: '#4493f8',
  'button-background': '#1f6feb', 'button-foreground': '#ffffff', 'editorWarning-foreground': '#d29922',
  'editorWidget-background': '#151b23', errorForeground: '#f85149', 'charts-blue': '#58a6ff', 'charts-orange': '#e5a248',
  'charts-green': '#3fb950', 'charts-purple': '#bc8cff', 'editor-selectionBackground': 'rgba(56,139,253,.3)',
  'list-activeSelectionBackground': 'rgba(56,139,253,.2)',
};
const variables = values => Object.entries(values).map(([name, value]) => `--vscode-${name}:${value}`).join(';');
const theme = `:root{color-scheme:light dark;${variables(light)}}@media(prefers-color-scheme:dark){:root{${variables(dark)}}}`
  + 'body{padding-bottom:60px}';

/** Bundle one TypeScript entry in memory. */
async function bundle(options) {
  const result = await esbuild.build({ bundle: true, write: false, logLevel: 'silent', legalComments: 'none', ...options });
  return result.outputFiles[0].text;
}

async function page() {
  // The page: webview.ts has no import, so it is run here to get its text.
  const webview = { exports: {} };
  new Function('module', 'exports', await bundle({
    entryPoints: [path.join(root, 'src/typescript/report/webview.ts')], format: 'cjs', platform: 'node' }))(webview, webview.exports);
  const html = webview.exports.reportHtml(NONCE);
  const used = new Set([...html.matchAll(/var\(--vscode-([A-Za-z-]+)/g)].map(match => match[1]));
  const missing = [...used].filter(name => !(name in light) || (name !== 'font-family' && !(name in dark)));
  if (missing.length) throw new Error(`webview.ts uses --vscode-${missing.join(', --vscode-')}: give it a colour in scripts/build-report.js`);

  // The host: the model of the report, for a browser. profile/index.ts hashes sources with Node's
  // crypto for the editor; nothing in the page calls that, so the module is replaced by a stub.
  const host = (await bundle({
    stdin: { contents: "import { mount } from './src/typescript/report/standalone'; mount();", resolveDir: root, loader: 'ts' },
    format: 'iife', platform: 'browser', target: 'es2020', minify: true,
    define: { 'process.platform': '"browser"' },
    plugins: [{ name: 'no-node-crypto', setup(build) {
      build.onResolve({ filter: /^crypto$/ }, () => ({ path: 'crypto', namespace: 'stub' }));
      build.onLoad({ filter: /.*/, namespace: 'stub' }, () => ({
        contents: "export function createHash() { throw new Error('source hashes are not computed in the page'); }" }));
    } }],
  })).trim();
  for (const text of ['</script', NONCE, DATA]) if (host.includes(text)) throw new Error(`the bundled host holds ${text}`);

  const once = (text, find, replacement) => {
    if (text.split(find).length !== 2) throw new Error(`expected one ${find} in the page of webview.ts`);
    return text.replace(find, () => replacement);
  };
  const script = `<script nonce="${NONCE}">`;
  let out = once(html, '<!DOCTYPE html>', '<!DOCTYPE html>\n<!-- Generated by scripts/build-report.js from src/typescript/report. Do not edit. -->\n');
  out = once(out, '</style></head>', `</style><style>${theme}</style></head>`);
  out = once(out, script, `<script type="application/json" id="pmg-data" nonce="${NONCE}">${DATA}</script>\n${script}${host}</script>\n${script}`);
  return out.endsWith('\n') ? out : out + '\n';
}

page().then(text => {
  if (!process.argv.includes('--check')) {
    fs.writeFileSync(target, text);
    console.log(`wrote ${path.relative(root, target)} (${(text.length / 1024).toFixed(0)} KB)`);
    return;
  }
  const current = fs.existsSync(target) ? fs.readFileSync(target, 'utf8').replace(/\r\n/g, '\n') : '';
  if (current !== text) {
    console.error(`${path.relative(root, target)} is not what the report sources give: run npm run build:report and commit the file`);
    process.exitCode = 1;
  } else console.log('PASS the report page of the pip package is built from the current report sources');
}).catch(error => {
  console.error(`build-report: ${error.message}`);
  process.exitCode = 1;
});
