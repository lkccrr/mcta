#!/bin/bash
# sh: show TITEL lines in POTCAR (elements and pseudopotential types)
test -s POTCAR && grep TITEL POTCAR || echo 'No POTCAR file!'
