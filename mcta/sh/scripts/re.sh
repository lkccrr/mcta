#!/bin/bash
# re: check whether OUTCAR reached the convergence criteria
test -s OUTCAR && {
  grep 'reached required accuracy' OUTCAR > /dev/null && { echo -n "reached required accuracy: "; pwd; } || { printf "%27s" ': '; pwd && exit 1; }
} || echo 'No OUTCAR file!'
