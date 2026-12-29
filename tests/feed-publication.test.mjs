import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync, readFileSync} from 'node:fs';

const pages = readFileSync(".github/workflows/pages.yml", "utf8");

test("Pages builds from main when the Mac publisher pushes", () => {
  assert.equal(existsSync(".github/workflows/refresh-routed-feed.yml"), false);
  assert.doesNotMatch(pages, /workflow_run:|news-feed-latest/);
  assert.match(pages, /push:\s+branches: \["main"\]/);
  assert.match(pages, /uses: actions\/checkout@v\d+\s+with:\s+ref: \$\{\{ github\.ref == 'refs\/heads\/main' && 'main' \|\| github\.ref \}\}/);
  assert.match(pages, /test -f news-digests\/index\.json/);
});

test('pages.yml publishes only the allowlisted build', () => {
  assert.match(pages,/python scripts\/build-public\.py --output "\$RUNNER_TEMP\/_site"/);
  assert.match(pages,/tar --dereference --hard-dereference --directory "\$RUNNER_TEMP\/_site"/);
  assert.match(pages,/chmod -R \+rX "\$RUNNER_TEMP\/_site"/);
  assert.match(pages,/actions\/deploy-pages@/);
  assert.doesNotMatch(pages,/--directory \.\s/);
  assert.match(pages,/bad=\$\(find \. /);
});

test('Pages and OIDC permissions are granted to the deploy job only', () => {
  const top=pages.slice(pages.indexOf('\npermissions:'),pages.indexOf('\nconcurrency:'));
  assert.doesNotMatch(top,/pages: write|id-token: write/);
  const deploy=pages.slice(pages.indexOf('\n  deploy:'));
  assert.match(deploy,/pages: write/);
  assert.match(deploy,/id-token: write/);
});
