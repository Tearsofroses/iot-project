# Report build. Requires TeX Live with LuaLaTeX, latexmk and biber (see report/README.md).
#   make         build build/main.pdf (+ a copy named as the course requires)
#   make watch   rebuild on every save
#   make todo    list the remaining [TODO] markers
#   make final   build and fail if any \todo{} is left (use before submitting)
#   make clean   remove build/
MAIN    := main
# Submission name required by the course: [ClassCode]_[GroupCode]_IoTReport.pdf.
# The members are in classes CC01 and CC02; the group code is the members' student IDs.
PDFNAME ?= CC01-CC02_2353101-2353192-2353169_IoTReport.pdf
TODOS    = grep -rn --include='*.tex' '\\todo{' chapters main.tex meta.tex

.PHONY: all pdf watch todo final clean

all: pdf

pdf:
	latexmk $(MAIN).tex
	cp build/$(MAIN).pdf build/$(PDFNAME)

watch:
	latexmk -pvc -view=none $(MAIN).tex

todo:
	@$(TODOS) || true
	@echo "Remaining TODO markers: $$($(TODOS) | wc -l)"

final: pdf
	@n=$$($(TODOS) | wc -l); \
	if [ "$$n" -gt 0 ]; then echo "$$n lines with TODO markers left, run 'make todo'"; exit 1; fi

clean:
	latexmk -C $(MAIN).tex
	rm -rf build
