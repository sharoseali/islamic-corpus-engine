# Bundled fonts

Every typeface the site uses is served from this directory through
`next/font/local` (see `src/app/[locale]/layout.tsx`). Nothing is fetched
from Google at build time or at run time, so builds are reproducible on
CI, in Docker and offline, and readers never contact a third party for
type.

The files are the subset woff2 builds that Google Fonts distributes
(Latin subset for the Latin faces, Arabic subset for the Arabic faces),
downloaded on 2026-12-04. All are licensed under the SIL Open Font
License 1.1:

| File prefix | Typeface | Use |
|---|---|---|
| `inter-` | Inter (variable 100 to 900) | Latin interface text |
| `eb-garamond-` | EB Garamond (variable 400 to 800, roman and italic) | Latin headings |
| `amiri-` | Amiri 400 and 700 | Arabic text, Quran |
| `noto-naskh-arabic-` | Noto Naskh Arabic (variable) | Arabic interface fallback |
| `noto-nastaliq-urdu-` | Noto Nastaliq Urdu (variable) | Urdu, when selected |
| `scheherazade-new-` | Scheherazade New 400 to 700 | Urdu text |
| `amiri-honorifics` | Amiri subset to U+FDF0-FDFF (6 KB) | ﷺ and related ligatures inside Latin text |

To refresh a face, download the subset file again and keep the name
scheme `<family>-<subset>-<weight>-<style>.woff2`.
