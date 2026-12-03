# Measuring the war in Gaza from 3 m satellite imagery

MUSA 5500 final project. Five PlanetScope images, one per March from 2022 to 2026,
on a single 3 m grid over the 365 km² Gaza Strip. Two of the five predate October
2023, and comparing those two with each other gives the control that every result
is quoted against.

- **Analysis:** [`notebooks/gaza_change_detection.ipynb`](notebooks/gaza_change_detection.ipynb) — runs end to end
- **Site:** `docs/index.html`
- **Slides:** `slides/index.qmd` (Quarto reveal.js), rendered into `docs/slides/`

## Headline results

| | Pre-war control | 2024 | 2026 |
|---|---|---|---|
| Farmland that lost vegetation | 11.8% | 45.6% | 15.3% |
| Buildings destroyed (strip) | — | — | 34.4% |

North Gaza lost the largest *share* of its buildings (49.2%), not Khan Yunis, which
only leads on raw counts because it has the most buildings.

## Publishing to GitHub Pages

The site is plain static HTML — no build step, no Jekyll.

```bash
git remote add origin git@github.com:<you>/gaza-change-detection.git
git push -u origin main
```

Then in the repository: **Settings → Pages → Source: Deploy from a branch →
`main` / `/docs`**. The site appears at `https://<you>.github.io/gaza-change-detection/`
and the deck at `/slides/`.

`docs/.nojekyll` is present so GitHub serves the files as-is.

> The imagery is licensed to this account for education and research. Check Planet's
> terms before making derived imagery public.

## Rebuilding

```bash
# figures, from the notebook
jupyter lab notebooks/gaza_change_detection.ipynb

# slides
quarto render slides/index.qmd --to revealjs
cp -R slides/index.html slides/index_files slides/fig docs/slides/
```

## Data sources

| Source | Use | Licence |
|---|---|---|
| Planet PlanetScope PSB.SD | 8-band surface reflectance, 3 m, 71 scenes | Education & Research |
| UNOSAT CDA (11 Oct 2025) | 198,308 damage sites, 14 rounds | CC-BY-SA |
| UNOSAT & FAO (Apr 2024) | Gaza cropland damage, defines the farmland extent | CC-BY-SA |
| HOT OpenStreetMap | Gaza buildings baseline before 7 Oct 2023, 330,140 footprints | ODbL |
| OCHA oPt | Health facility locations | CC-BY |
| geoBoundaries gbOpen PSE ADM2 | Governorate boundaries | CC-BY |

Raw and processed imagery is excluded from the repository; see `.gitignore`.
