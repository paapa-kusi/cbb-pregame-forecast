const { defineConfig } = require('@playwright/test');

module.exports = defineConfig({
  testDir: __dirname,
  snapshotPathTemplate: '{testDir}/../../docs/product/{arg}{ext}',
  outputDir: '../../build/playwright',
  workers: 1,
  use: {
    channel: 'chrome',
    deviceScaleFactor: 1,
    contextOptions: { reducedMotion: 'reduce' },
    trace: 'retain-on-failure',
  },
  projects: [[1440, 900], [390, 844]].map(([width, height]) => ({
    name: String(width),
    use: { viewport: {width, height} },
  })),
});
