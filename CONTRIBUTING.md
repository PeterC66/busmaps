# Contributing

Thank you for helping. Most mistakes on a map are not fixed here: if a bus is wrong, tell the bus company or the council; my maps redraw themselves from the bus companies' data. If a street, river or landmark is missing or wrong, anyone can correct it in [OpenStreetMap](https://www.openstreetmap.org/). The town's map is redrawn by itself when the bus data changes, or when somebody asks for a rebuild after fixing OpenStreetMap.

## Reporting a mistake, or asking for a rebuild

Use the two buttons on the town's page. What you write there is published as an issue in this repository, which anyone can read, so leave out your own personal details and anyone else's. A report is answered automatically by what it is about, and closed after 60 days. If one contains personal details, yours or anyone else's, email info@busmaps.uk with its link and I will delete the whole report. To say something privately, email that address instead.

## The terms a contribution is made under

This repository has two licences, and a contribution is made under the one that covers what it changes:

- **Code** (the pipeline, the site builder, the tests, the Worker): the [MIT licence](LICENSE).
- **Maps, pages and data** (the town list, the files in `towns/`, `site/data/` and `state/`, and the words on the pages): [Creative Commons Attribution 4.0](LICENSE-maps.md), except the OpenStreetMap files that file names, which stay under the Open Database Licence.

By opening a pull request you confirm that you have the right to contribute what it contains under that licence, and you agree that it is licensed under it. The BusMaps.uk logo, symbol and favicon are the project's mark and are not open to contribution.

The engine that draws the sheets is not in this repository: it is in `PeterC66/claude-skills`, under its own licence.
