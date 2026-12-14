# KDP Preflight CLI & Rules (`kdp-preflight-cli`)

Zero-dependency Python CLI and machine-readable JSON rules (`kdp-rules.json`) for calculating **Amazon KDP paperback & hardcover spine width**, **full cover wrap size**, **minimum inside (gutter) margins**, and **300 DPI image checks** before you upload to KDP.

## Quick start

Requires Python 3.10+. No external packages.

The PDF command estimates trim and page count from page boxes. Supply actual margins and image dimensions to `check` for those checks. For a local browser check and a printable designer brief, use the [free Glava calculator](https://getglava.app/tools/kdp-cover-calculator#interior). The CLI covers black ink. The calculator also supports standard and premium color.

```bash
pipx install kdp-preflight-cli   # or: pip install kdp-preflight-cli · or run once with uvx (below)

# 1. Inspect an actual exported PDF manuscript (page count, trim size, spine, wrap, KDP checks)
uvx --from kdp-preflight-cli kdp-preflight pdf manuscript.pdf --paper white

# 2. Paperback cover wrap + spine calculation (5.5 × 8.5 in, 174 pages, white paper)
kdp-preflight cover --trim 5.5x8.5 --pages 174 --paper white

# 3. Hardcover (case laminate) cover wrap (6 × 9 in, 300 pages, cream paper)
kdp-preflight cover --trim 6x9 --pages 300 --paper cream --binding hardcover

# 4. Preflight check on margins, page range, trim, and image resolution
kdp-preflight check --trim 6x9 --pages 320 --paper white --inside 0.625 --outside 0.5 --image-px 1800x2700 --image-in 6x9

# JSON output for scripts or build pipelines (also works standalone via `python3 kdp_preflight.py`)
kdp-preflight pdf manuscript.pdf --paper cream --json
```

---

## Amazon KDP reference rules

### Minimum inside (gutter) margin by page count
| Pages | Minimum inside margin | Outside margin (no bleed) | Outside margin (with bleed) |
|---|---:|---:|---:|
| 24–150 | `0.375 in` | `0.25 in` | `0.375 in` |
| 151–300 | `0.500 in` | `0.25 in` | `0.375 in` |
| 301–500 | `0.625 in` | `0.25 in` | `0.375 in` |
| 501–700 | `0.750 in` | `0.25 in` | `0.375 in` |
| 701–828 | `0.875 in` | `0.25 in` | `0.375 in` |

### Spine thickness & page limits (black-and-white interior)
- **White paper:** `0.002252 in` per page · Common paperback trims `24–828` pages
- **Cream paper:** `0.002500 in` per page · Common paperback trims `24–776` pages
- **Spine text minimum (paperback):** `79` pages (with `0.0625 in` clearance to each fold)
- **Hardcover (case laminate):** `75–550` pages · `0.189 in` added to spine · supported trims: `5.5×8.5`, `6×9`, `6.14×9.21`, `7×10`, `8.25×11` in
- **Images:** minimum `300 dpi` at printed size

All formulas match Amazon KDP's cover calculator ([G201953020](https://kdp.amazon.com/en_US/help/topic/G201953020), [G201834180](https://kdp.amazon.com/en_US/help/topic/G201834180)).

---

## FAQ

### What is the KDP minimum inside (gutter) margin by page count?
Amazon KDP steps the minimum inside margin up with page count: `0.375 in` (24–150 pages), `0.5 in` (151–300 pages), `0.625 in` (301–500 pages), `0.75 in` (501–700 pages), and `0.875 in` (701–828 pages).

Amazon.com caps 8.5 × 11 and 8.5 × 8.5 at 590 white or 550 cream pages. For 8.25 × 6 and 8.25 square the caps are 800 and 750. For 8.27 × 11.69 they are 780 and 730. Check [Amazon’s trim table](https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6) for your marketplace. A custom size needs confirmation. The PDF scan reads page boxes and counts only. It cannot verify artwork or text placement.

### How do I calculate Amazon KDP paperback and hardcover spine width?
Multiply your even page count by `0.002252 in` for white paper or `0.0025 in` for cream paper. For KDP case-laminate hardcovers (75–550 pages), add `0.189 in` to the paperback spine width. Run `python3 kdp_preflight.py cover --trim 5.5x8.5 --pages 174 --paper white` for exact wrap dimensions.

### What causes most KDP paperback upload rejections?
The top three triggers are inside margins too narrow for the final page count, outside text crossing the `0.25 in` (`0.375 in` with bleed) safe zone, and images below `300 dpi` at print size. [Glava](https://getglava.app) runs these KDP checks live in the browser before exporting your print PDF, cover wrap, and EPUB 3.

---

## Want automatic KDP typesetting + cover wrap in the browser?

If you want to drop in a `.docx` or Markdown manuscript and export a KDP-checked interior PDF, full cover wrap PDF, and EPUB 3 directly in your browser (Windows, Mac, Linux), check out **[Glava](https://getglava.app)**.

## License

MIT
