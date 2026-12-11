const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const markup = fs.readFileSync('webdashboard/static/index.html', 'utf8');
const css = fs.readFileSync('webdashboard/static/style.css', 'utf8');
assert.match(markup, /class="brand-block"[\s\S]*?<div class="brand">[^\n]+EnergyWizard(?:<\/span>)?<\/div>\s+<span id="running-version"/);
assert.match(css, /\[data-status="up_to_date"\].*var\(--acc\)/);
assert.match(css, /\[data-status="update_available"\].*var\(--bad\)/);

const badge = {dataset: {}, setAttribute(name, value) { this[name] = value; }};
let response = {running: '1.2.116-staging.25', status: 'up_to_date'};
const context = vm.createContext({
    document: {hidden: false, getElementById(id) {
        return id === 'shell' ? {classList: {contains: () => true}} : badge;
    }},
    I18N: {tr: value => value},
    api: async () => { if (!response) throw Error('offline'); return response; },
});
vm.runInContext(source.slice(source.indexOf('function showRunningVersion('), source.indexOf('async function boot()')), context);

(async () => {
    await context.refreshRunningVersion();
    assert.equal(badge.textContent, '1.2.116-staging.25');
    assert.equal(badge.dataset.status, 'up_to_date');
    response = {...response, status: 'update_available'};
    await context.refreshRunningVersion();
    assert.equal(badge.dataset.status, 'update_available');
    assert.match(badge['aria-label'], /Ny version tillgänglig/);
    response = null;
    await context.refreshRunningVersion();
    assert.equal(badge.dataset.status, 'unknown');
    assert.equal(badge.textContent, '1.2.116-staging.25');
    console.log('Dashboard version placement, current, update, and offline states verified');
})().catch(error => { console.error(error); process.exitCode = 1; });
