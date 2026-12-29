// Run: node --test tests/font-size-floor.test.cjs
const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

test('label font sizes never fall below 12 CSS pixels', async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    await page.addStyleTag({ path: path.join(__dirname, '..', 'styles.css') });

    for (const width of [390, 767, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const { checked, failures } = await page.evaluate(() => {
        const probe = document.createElement('span');
        document.body.appendChild(probe);
        const failures = [];
        let checked = 0;

        function inspect(rules) {
          for (const rule of rules) {
            if (rule instanceof CSSMediaRule && !matchMedia(rule.conditionText).matches) continue;
            if (rule.cssRules) inspect(rule.cssRules);
            if (!(rule instanceof CSSStyleRule)) continue;
            const value = rule.style.fontSize;
            if (!value || !/--mobile-label-size|(?:^|[( ])(?:\d*\.?\d+)(?:px|rem)\b/.test(value)) continue;
            probe.style.fontSize = value;
            const size = parseFloat(getComputedStyle(probe).fontSize);
            checked++;
            if (size < 12) {
              failures.push(`${rule.selectorText}: ${value} => ${size}px`);
            }
          }
        }

        inspect(document.styleSheets[0].cssRules);
        probe.remove();
        return { checked, failures };
      });
      assert.ok(checked > 0, 'No font-size declarations inspected');
      assert.deepEqual(failures, [], `${width}px viewport:\n${failures.join('\n')}`);
    }
  } finally {
    await browser.close();
  }
});
