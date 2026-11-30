# Builds LAB_SESSION.pdf from LAB_SESSION.md (needs pandoc + LuaLaTeX, same TeX Live as report/).
LAB_SESSION.pdf: LAB_SESSION.md pdf-header.tex
	pandoc LAB_SESSION.md -o $@ --pdf-engine=lualatex -H pdf-header.tex --toc --toc-depth=2 --no-highlight \
	  -V geometry:a4paper,margin=2cm -V mainfont="DejaVu Serif" -V sansfont="DejaVu Sans" \
	  -V monofont="DejaVu Sans Mono" -V fontsize=10pt -V colorlinks=true -V linkcolor=blue \
	  -V urlcolor=blue -V toccolor=black
