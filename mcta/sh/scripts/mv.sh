#!/bin/bash
# mv: move CONTCAR to POSCAR
[ -s CONTCAR ] && { mv CONTCAR POSCAR; echo -n "mv CONTCAR POSCAR: "; pwd; } || echo 'No CONTCAR file!'
