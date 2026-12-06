# Showcase screenshot

The README hero captures the tracked `showcase/index.html` offline at 1440×900 using Playwright and Chrome. The local source revision was `90f0ff802c3dfcdf924795283db0db0852d0cb4c`. The matchup card is labeled synthetic.

With the pinned browser tools installed from `.github/ci/package-lock.json`, run this command from the repository root. Use an absolute file URL for the checked-out page.

```sh
.github/ci/node_modules/.bin/playwright screenshot --browser chromium --channel chrome --viewport-size 1440,900 --wait-for-selector '#archive-controls button' "file://$PWD/showcase/index.html" docs/images/showcase.png
```

Captured PNG SHA-256 `4b3bd4bd5fac141f2c41047862bd80d4bdb735650aea2fb70aa21c5339860b9a`. Fonts and render details can vary with the machine.
