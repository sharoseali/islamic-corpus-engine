# Bundled font subsets

`amiri-honorifics.woff2` (6 KB) is the Amiri typeface (SIL Open Font
License 1.1, https://github.com/aliftype/amiri) subset to U+FDF0-FDFF,
the Arabic honorific ligatures such as ﷺ and ﷽ that occur inside English
translations. `layout.tsx` declares it with that `unicode-range` and puts
it first in the Latin font stacks, so it is used for those characters
only. Everything else is served by next/font/google.
