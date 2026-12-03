# Fonts for the README chart

Comic Neue Regular and Bold (https://github.com/crozynski/comicneue), licensed under the
SIL Open Font License 1.1 (`OFL.txt`). Cut down with fontTools' `pyftsubset` to printable
ASCII, U+2212 (minus) and U+00B7 (middle dot):

    pyftsubset ComicNeue-Regular.ttf --unicodes="U+0020-007E,U+2212,U+00B7" \
        --layout-features=kern --flavor=woff2 --output-file=ComicNeue-Regular-subset.woff2

`scripts/progress.py plot` embeds the WOFF2 files in the SVGs; `preview` renders with the
TTF files (the same command without `--flavor`).
