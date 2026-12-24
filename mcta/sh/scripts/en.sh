#!/bin/bash
# en: display the energy of each electronic step
test -s OUTCAR && grep 'energy  without entropy=' OUTCAR || echo 'No energy data!'
