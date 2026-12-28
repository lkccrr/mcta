#!/bin/bash
# cp: copy CONTCAR to POSCAR
[ -s CONTCAR ] && { cp CONTCAR POSCAR; echo -n "cp CONTCAR POSCAR: "; pwd; } || echo 'No CONTCAR file!'
