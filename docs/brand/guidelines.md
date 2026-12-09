# Pregame Ledger brand guidelines

Version 1, issued 2026-12-08 by the iteration 2 brand designer (Claude, `claude-sonnet-5-5`). The rendered sheet is [`showcase/brand/index.html`](../../showcase/brand/index.html), an offline route that opens from disk. The project name stays **Pregame Ledger**; no design reason required a rename.

## Concept

Broadcast scouting desk × sports magazine. The desk speaks loudly in a condensed display face and reads like a ledger in the system text stack. Every claim is dated. The one accent, tip-off orange, stands for the **exclusive cutoff**: the moment after which no evidence counts.

**Mark.** The corner of a half court. Sideline and baseline form the **L**. The lane and free-throw arc form the **P**. The orange tick crossing the baseline is the cutoff. Built on a 64-unit grid with 7-unit strokes and a 5-unit tick. Original geometry; it borrows no existing logo.

**Lockup.** Mark tile plus a two-line uppercase wordmark, PREGAME / LEDGER, set in Big Shoulders Display 800. Clear space is two tile radii on every side. Use the inline variant in headers under 56 px tall. Below 16 px, use the wordmark only.

## Tokens (`showcase/brand/brand.css`)

| Token | Value | Intended use | Measured contrast |
| --- | --- | --- | --- |
| `--court-ink` | `#0E1520` | Primary surface | Paper on ink 15.74:1 |
| `--court-paper` | `#F4EDE1` | Text on ink, light surface | — |
| `--court-accent` | `#FF5B1F` | Cutoff tick, selected row, focus ring on ink. Nothing else. | 5.90:1 on ink, 2.67:1 on paper (not for text on paper) |
| `--court-wood` | `#C8874A` | Court lines, motif, locked/pending state | 6.12:1 on ink |
| `--court-line` | `#33465C` | Decorative rules on ink only | 1.89:1 on ink (not for control borders) |
| `--court-panel` | `#172231` | Raised surface on ink | Paper 13.78:1 |
| `--court-muted` | `#93A0B2` | Secondary text on ink | 6.90:1 ink, 6.04:1 panel |
| `--court-line-strong` | `#647C99` | Control borders, archive state | 4.26:1 ink, 3.73:1 panel |
| `--court-accent-deep` | `#B23A0A` | Accent text and focus on paper | 5.15:1 paper |
| `--court-muted-paper` | `#566173` | Secondary text on paper | 5.38:1 paper |
| `--court-line-paper` | `#8C8172` | Control borders on paper | 3.28:1 paper |
| `--court-display` | Big Shoulders Display PL → Arial Narrow → system | Headlines, matchups, scoreboard figures, section numbers | — |
| `--court-text` | `system-ui` stack | Sentences, labels, tables, all body copy | — |
| `--court-step--1…4` | 13 px to `clamp(4rem, 11vw, 8.5rem)` | Type scale | — |
| `--court-radius`, `--court-gap`, `--court-target` | 4 px, `clamp(16–32px)`, 44 px | Corners, rhythm, minimum target | — |

The contrast ratios are measured with the WCAG 2.x relative-luminance formula in a local Python check, not estimated.

### Evidence states

| Token | Label (always shown) | Bar cue |
| --- | --- | --- |
| `--court-state-locked` (wood) | Locked · awaiting eligible final | Solid. Omit final and error. |
| `--court-state-settled` (paper) | Settled · official final | Solid. Show final and errors. |
| `--court-state-withheld` (muted) | Withheld · sparse history | Dashed. Forecast and baseline unavailable. |
| `--court-state-horizon` (line-strong) | Outside lock horizon | Dashed. Forecast and baseline unavailable. |
| `--court-state-archive` (line-strong) | Archive only · verified lock unavailable | Hollow. Dated sources, no lock. |

These state names follow [`docs/product/receipts.md`](../product/receipts.md). Orange is never a state colour. Use `.court-chip[data-state=…]` on ink and add `.court-chip--paper` on paper.

**League.** `.court-league[data-league="mens"]` is a solid pill and `[data-league="womens"]` is an outlined pill, in the same colour. Wrap the men's label in a `<span>` so it picks up the knockout colour. Never code leagues by hue.

## Type

- **Display:** Big Shoulders Display by Patric King, SIL OFL 1.1, no Reserved Font Name. Upstream: `google/fonts` commit `1179807583d55291a13604e30b6affd988d08bb4`, path `ofl/bigshouldersdisplay/BigShouldersDisplay[wght].ttf` (SHA-256 `60e208dc…b720`). Google Fonts records the source repository as `googlefonts/big_shoulders` at `41153e6fe01d218e933919a1d08c8e45065bc8fe`. Its own `upstream_info.md` notes that the v2.000 binary probably came from `465a9c592f06d493841b35dca5d248c8142b75f8`.
- **Subset method:** run with locally installed fontTools 4.54.1; nothing was installed. First, `fonttools varLib.instancer BSD.ttf wght=500:900` limits the weight axis. Then `pyftsubset … --unicodes="U+0020-007E,U+00A0,U+00B7,U+00D7,U+2013-2014,U+2018-201D,U+2022,U+2026,U+2190,U+2192,U+2212" --layout-features='kern,liga,lnum,tnum,case' --flavor=woff --no-hinting --desubroutinize`. The output is `showcase/brand/fonts/big-shoulders-display-subset.woff`, 18,876 bytes, SHA-256 `15c108e0…5e8f`. The file is WOFF, not WOFF2, because brotli is not installed locally. The family is renamed in CSS only, as `Big Shoulders Display PL`. `fonts/OFL.txt` ships alongside it.
- **Text:** system stack only. Use `font-variant-numeric: tabular-nums` on every figure column. Body text is at least 16 px with a 1.55 line height. Never set paragraphs in the display face, and never set the display face below 18 px.
- That makes two families in total. The existing desk's `ui-monospace` `--mono` is a builder decision; the brand does not require it.

## Court geometry (`showcase/brand/court.svg`)

The drawing is an NCAA half court at 1 unit = 0.1 ft, baseline at the top. It shows a 12 × 19 ft lane and a 6 ft free-throw circle, dashed inside the lane. The rim centre is 5.25 ft from the baseline, the restricted arc has a 4 ft radius, and the three-point arc has a 22 ft 1.75 in radius with 21 ft 7.75 in corners. The half-court circle is also included. The lane block and hash marks are stylised. Stroke colour is wood.

- In a hero or empty state, use wood at 22–35% opacity. Behind data panels, use wood under 12%. Never place it behind body text at full strength.
- To tint it, use `<span class="court-motif" aria-hidden="true">` and set `color`. The mask is an inline data-URI copy of `court.svg`, because a `mask: url(file)` request is CORS-blocked under `file://`. This was observed locally in headless Chromium. If you edit `court.svg`, regenerate the data URI.

## Do / Don't

- **Do:** use orange for one thing per view. Date every snapshot ("Data as of Dec. 7, 2026"). Name every state in words. Keep the mark on ink or paper.
- **Don't:** write "tonight", "live" or "today" over archived data. Use orange text on paper; use `--court-accent-deep` instead. Colour-code leagues. Stretch, recolour or rotate the mark, or move its tick. Set paragraphs in the display face.

## UI-builder handoff

1. Link `brand/brand.css` before page CSS. Map existing variables onto the tokens. For example, in `styles.css` the existing `--ink`, `--text`, `--accent` and `--rule` become `--court-ink`, `--court-paper`, `--court-accent` and `--court-line-strong`. Keep the token names stable.
2. Header lockup markup (the asset path is relative to `showcase/`):
   ```html
   <a class="brand-lockup" href="./scouting-story.html" aria-label="Pregame Ledger scouting desk">
     <img class="brand-lockup__mark" src="brand/logo.svg" alt="" width="40" height="40">
     <span class="brand-lockup__word"><span>Pregame</span><span>Ledger</span></span>
   </a>
   ```
3. Use `brand/logo.svg` as the favicon or mark, and `brand/court.svg` (or `.court-motif`) as the motif. `brand/logo-lockup.svg` is an outlined lockup for README and social use; its glyphs are converted to paths, so it needs no font.
4. Use `.court-chip` and `.court-league` for status and league in desk rows.
5. The masthead lockup and the footer "Back to the scouting desk" link on `/brand` point to `../scouting-story.html`, as the UI builder requested.

### Packaging list (relative to `showcase/`)

```
brand/index.html
brand/brand.css
brand/guidelines.css
brand/logo.svg
brand/logo-lockup.svg
brand/court.svg
brand/fonts/big-shoulders-display-subset.woff
brand/fonts/OFL.txt
```

## References and skill receipts

| Source | How opened | Pattern borrowed |
| --- | --- | --- |
| crema-template.modulify.website | T3 Preview, screenshot plus accessibility tree | Oversized typographic focal point with one coloured word ("before **tip.**"), deliberately warm paper tone |
| kubik-template.modulify.website | T3 Preview DOM read. The screenshot timed out twice. | Drafting-grid hero, oversized condensed uppercase (their face is Antonio; we use a different family), sheet/figure labelling ("Sheet BR-01"), dark/metal contrast |
| flow-craft-template.modulify.website | T3 Preview DOM read. The screenshot timed out. | Direct search field as the focal point of a panel, offset dimensional panels |

Only patterns were borrowed: no copy, assets, fonts or layouts. The reference sites were treated as data.

The designer read UI UX Pro Max at `ad81b313fe9708039bde40a286605540bab736e9` via raw GitHub: `README.md`, `.claude/skills/ui-ux-pro-max/SKILL.md` and `.claude/skills/ui-ux-pro-max/references/quick-reference.md`. Nothing was installed and no scripts ran, so no database search result was used. The decisions applied came from the built-in quick-reference rules: contrast of 4.5:1 for text and 3:1 for controls, visible 3 px focus, colour never the only cue, 44 px targets, 16 px body text, tabular numerals, semantic tokens, `font-display: swap`, and reduced motion.

The designer also read the project skills `.omp/skills/{plan-test-build,public-source-research,superpowers-portfolio,independent-review,portfolio-evidence,source-evidence-gate}/SKILL.md`. No installed upstream Superpowers skill files were opened in this pass.

## Verification (measured locally, 2026-12-08)

A local Playwright 1.58.2 script, kept outside the repo, ran with the cached headless Chromium-1255 and loaded `file://…/showcase/brand/index.html` at 1440×900 and 390×844. At both widths:

- Horizontal overflow was 0 px.
- axe-core (wcag2a/aa, wcag21aa, wcag22aa, best-practice) found 0 violations.
- There were no broken images, and the font status was `loaded`.
- Tab 1 reached the skip link and Tab 2 the masthead lockup. Enter on the lockup navigated to `scouting-story.html`, and Enter on the focused footer link also navigated to `scouting-story.html`.

The remaining console errors are axe-core's own XHR reads of the stylesheets under `file://`; the page itself has no errors. Not checked: forced-colours rendering, real-device Safari, or the brand tokens applied inside the desk pages, which belong to the builder.
