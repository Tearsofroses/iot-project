# Project report (LaTeX)

The course report, following `docs/course/IoTReport_Template.docx` section by section
(cover, submission info, task table, self-assessment table, chapters 1–6, references, appendix).
It replaces `docs/report/REPORT_DRAFT.md`, which is kept only as history.

## Where to get the PDF

- **Any push or PR** that touches `report/`: GitHub → Actions → "Report PDF" → the run → artifact
  **IoTReport**.
- **Latest `main`**: the pre-release **report-latest** on the Releases page.
- **Submission**: push a tag, e.g. `git tag v1.0 && git push origin v1.0`; the PDF is attached to
  release `v1.0` as `CC01-CC02_2353101-2353192-2353169_IoTReport.pdf`. The course asks for
  `[ClassCode]_[GroupCode]_IoTReport.pdf`; the members are in classes CC01 and CC02 and the group
  code is the three student IDs.

## Build locally

```bash
cd report
make          # build/main.pdf and build/CC01-CC02_2353101-2353192-2353169_IoTReport.pdf
make watch    # rebuild on save
make todo     # list what is still missing
make final    # fails while any \todo{} remains: run before submitting
make clean
```

Requirements: a TeX Live with LuaLaTeX, latexmk and biber.

| OS | Install |
|---|---|
| Ubuntu / Debian / WSL | `sudo apt install latexmk biber texlive-luatex texlive-latex-recommended texlive-latex-extra texlive-fonts-recommended texlive-pictures texlive-bibtex-extra fonts-lmodern lmodern` |
| Windows | MiKTeX (installs missing packages on first build) + Strawberry Perl for latexmk, or TeX Live |
| macOS | MacTeX (`brew install --cask mactex-no-gui`) |
| VS Code | the LaTeX Workshop extension picks up `latexmkrc` automatically |

LuaLaTeX is used so Vietnamese names can be typed directly in `meta.tex`.
Overleaf works too: upload the `report/` folder plus `docs/img/`, set the compiler to LuaLaTeX.

## Files

```
main.tex              document order
meta.tex              names, IDs, class/group, links  ← fill this first
preamble.tex          packages, layout, \todo{} and \el{} macros
chapters/00-front.tex cover, submission info, task + self-assessment tables, TOC, abbreviations
chapters/01..06       the six chapters required by the course
chapters/appendix.tex use of AI tools, reused material, demo video script
figures/              report-only figures; architecture.tikz is the Fig. 2.1 diagram
refs.bib              references (biblatex, IEEE style)
```

Screenshots shared with the docs live in `docs/img/` and are found automatically. To fill a
placeholder figure, save the image under the file name shown in the red box (for example
`report/figures/coreiot_dashboard.png`); the box is replaced by the image on the next build.

## What to fill in (see `make todo`)

1. `meta.tex`: names, IDs, e-mails, class and group codes, video and dashboard links, date.
2. Task assignment shares (`chapters/00-front.tex`), adding up to 100 %.
3. Screenshots: hardware photo, node web page, CoreIOT device list, dashboard, rule chain,
   notification, OTA; real-hardware gateway screenshots in `docs/img/`.
4. Chapter 4 measurements, then the evaluation and Chapter 5 summary.
5. Video timestamps in the self-assessment table.
6. The AI-use statement in the appendix (course rule 6).
