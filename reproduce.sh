#!/usr/bin/env bash
set -euo pipefail

# Runs the script of every study against the ResearchBox deposit, in the order of the paper. Each script
# prints the numbers that the paper reports for its study, in the order of the text, and writes them to the
# deposit's Other folder.
# Usage: bash reproduce.sh <folder of the downloaded ResearchBox deposit>
BOX="${1:?give the folder of the downloaded ResearchBox deposit}"

python "studies/01_study_1a.py" "${BOX}"
python "studies/02_study_1b.py" "${BOX}"
python "studies/03_study_1c.py" "${BOX}"
python "studies/04_study_2a.py" "${BOX}"
python "studies/05_study_2b.py" "${BOX}"
python "studies/06_study_3a.py" "${BOX}"
python "studies/07_study_3b.py" "${BOX}"
python "studies/08_study_3c.py" "${BOX}"
python "studies/09_study_4a.py" "${BOX}"
python "studies/10_study_4b.py" "${BOX}"
