#!/bin/bash
# pr: print external stress
test -s OUTCAR && grep 'external pressure =' OUTCAR > /dev/null && grep 'external pressure =' OUTCAR || echo 'No pressure data!'
