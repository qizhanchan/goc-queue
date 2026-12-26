# Sourced by the other scripts: sets GOC to the compiler to use.
if [ -z "${GOC:-}" ]; then
  if command -v goc >/dev/null; then GOC=goc; else GOC=../goc/bin/goc; fi
fi
export GOC
