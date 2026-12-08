# Politically neutral AI can create false balance on settled facts

## Overview

This repository contains the analysis and visualisation code for the paper "Politically neutral AI can create false balance on settled facts". The data, survey materials, codebooks and preregistrations of its four studies can be found on ResearchBox (https://researchbox.org/12072), in one section for each of Studies 1a to 4b.

The analysis includes:
- **Study 1a**: Neutrality instructions (50 language models answering 158 settled facts)
- **Study 1b**: Training for neutrality (20 open-weight models fine-tuned on 1,927 balanced answers)
- **Study 1c**: Deployed neutrality rules (Grok's replies on X before and after 18 August 2025)
- **Study 2a**: Settled science (conversations with an assistant; 517 US adults)
- **Study 2b**: Conspiracy claims (conversations with an assistant; 826 US adults)
- **Study 3a**: Choosing an assistant (for a paid quiz; 390 US adults)
- **Study 3b**: Across 32 models (neutral answers from 32 models; 415 US adults)
- **Study 3c**: Informational notices (notices above neutral answers; 779 US adults)
- **Study 4a**: Chatbot Arena votes (28,440 battles on settled facts)
- **Study 4b**: PRISM alignment ratings (3,388 conversation turns on settled facts)

## Repository Structure

```
├── analysis/                 # Statistical scripts of Studies 1a, 1b, 1c and 4a
│   └── figures/              # Scripts that draw every figure
├── chat_service/             # Chat service used in Studies 2a and 2b
├── eval_data/                # Settled facts, other item sets, prompts and the list of models
├── figures/                  # Figures 1 to 5 and Extended Data Figures 1 to 9 (PDF and PNG)
├── finetuning/               # LoRA and preference fine-tuning
├── generation/               # Prompt sets and answer generation
├── grokset/                  # Extract of GrokSet used in Study 1c, under GrokSet's licence (CC BY-NC 4.0)
├── lib/                      # Shared helpers for the OpenAI API
├── mechanism/                # Truth probes, activation patching and steering
├── sample_data/              # Sample of judged model answers
├── scoring/                  # Judging of the answers and the judge panel
├── source_data/              # Source data of every figure (CSV and Excel)
├── studies/                  # One script per study, which reproduces its results from the ResearchBox files
├── training_data/            # The 1,927 balanced answers used for fine-tuning, and the scripts that built them
├── figure_map.csv            # Script, source data and figure file of every figure
├── study_map.csv             # ResearchBox section, sample, preregistration and figures of every study
├── reproduce.sh              # Runs every script in studies/, in the order of the paper
├── requirements.txt          # Python packages for the analyses and figures
├── requirements-gpu.txt      # Python packages for fine-tuning, generation, judging and probes
├── LICENSE                   # Licence of the code
└── LICENSE-DATA              # Licence of the data and materials
```

## Setup

The study scripts and the figures require Python 3.13 and the packages in `requirements.txt`, at the versions pinned there: numpy 2.5.1, pandas 3.0.3, scipy 1.18.0, statsmodels 0.15.0, matplotlib 3.11.2, openpyxl 3.1.5, pillow 12.2.0 and playwright 1.60.0. The code has been tested on Microsoft Windows 11 Home (version 10.0.26300) with Python 3.13.13. No non-standard hardware is required. The scripts for fine-tuning, answer generation, judging and the probes use NVIDIA GPUs with CUDA and the packages in `requirements-gpu.txt`; the study scripts and the figures do not.

If you use virtualenv, create a new environment and install the required dependencies:

```bash
python -m venv neutrality
source neutrality/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
```

The last command installs the Chromium browser, with which the script of Figure 1 draws the figure. On a desktop computer (Intel Core Ultra 7 265F, 20 logical processors, 31.7 GB of memory), the new environment and the packages took about 160 seconds to install, with pip's cache turned off.

## Usage

### Demo

Download the ResearchBox deposit (https://researchbox.org/12072) and run the analysis script of Study 2a from its `Code` folder:

```bash
cd <folder of the downloaded deposit>/Code
python "Study 2a - py - 04 analysis.py"
```

The script reads the de-identified data of Study 2a from the deposit's `Data` and `Materials` folders and prints the numbers that the paper reports for Study 2a, under the paper's headings, 82 lines in all. It also writes the same lines to `Study 2a - txt - results.txt` in the deposit's `Other` folder. On the computer above, the demo took at most about 6 seconds.

### Study results

To reproduce the results of every study, run from this repository's folder:

```bash
bash reproduce.sh <folder of the downloaded deposit>
```

The scripts in `studies/` are numbered in the order of the paper, from `01_study_1a.py` to `10_study_4b.py`, and are the same scripts as in the deposit's `Code` folder. Each script reads its study's files from the deposit's `Data` and `Materials` folders and prints the numbers that the paper reports for that study in the main text, the Methods, the figure legends and Extended Data Table 1, in the order of the text and under the paper's headings, with the value as the paper prints it. The scripts of all studies except Study 4a then print some of the study's numbers in the Supplementary Information, under the headings of their sections. Each script also writes the same lines to the deposit's `Other` folder. For the age and sex of the participants of Studies 2a and 2b, the scripts print a reason in place of the number. Prolific's records of age and sex are not in the deposit, because each record has the participant's Prolific identifier, which we do not share. On the computer above, the 10 scripts took about 24 seconds in all.

The script `analysis/study_1c_grokset_event_study.py` rebuilds the three GrokSet tables of Study 1c in the deposit from the extract of GrokSet in `grokset/`. It writes every specification that we ran; in the deposit, we kept only the rows of the event tests and of the daily event study that the paper and its Supplementary Information report. A rebuilt number can differ from the deposited one in its last digits, because numerical libraries round differently on different computers. To rebuild the tables, run from this repository's folder:

```bash
python analysis/study_1c_grokset_event_study.py --extract grokset/grokset_conversations.csv --outdir <folder for the tables>
```

In the public copy of `analysis/study_1c_grok_threads.py`, we left out a coding of the askers' later messages that the paper does not report.

We computed the tables of the rating, choice and interaction tests of Study 4b in the ResearchBox deposit from the PRISM raters' scores and choices, which the PRISM authors distribute at the address in the paper's Data availability statement; the program that computed these tables is not in this repository or in the deposit, and `studies/10_study_4b.py` prints the numbers of Study 4b in the main text, the Methods, the figure legends, Extended Data Table 1 and Supplementary Information section 5.2 from these tables and from the deposited labels of the replies.

Six programs do not run from the deposits as they are. `analysis/study_1a_all_models.py`, `analysis/study_1a_equivalence.py` and `analysis/study_1a_reml.py` read the judges' labels of the models' answers from the folders of our runs, and the Zenodo record gives these labels under other folder names. `analysis/study_1c_grok_threads.py` and `analysis/study_4a_chatbot_arena.py` read each judge's labels of the Grok threads and of the Chatbot Arena comparisons from the files of our runs, and in the deposit, we give only the classes that we built from these labels. `analysis/study_1c_grok_threads.py` and `analysis/study_1c_pretrend_diagnostics.py` also read the panel of Grok threads under the column names of our runs; in the deposit, we give this panel as `Study 1c - csv - Grok threads.csv`, with four columns renamed and three left out.

In `eval_data/study_1a_models.csv`, we give the 40 open-weight models of Study 1a, one per row, with the model's key (`key`), its name in the paper (`label`) and its laboratory (`lab`). The script `analysis/study_1a_all_models.py` reads the models from this file.

### Programs for each part of the paper

In the table below, we give the program that prints the numbers of each part of the paper or draws its figures.

| Part of the paper | Program |
| --- | --- |
| The numbers of each study in the main text, the Methods, the figure legends and Extended Data Table 1 | The study's script in `studies/` |
| Some numbers of Studies 1a to 4b in the Supplementary Information | The study's script in `studies/`, after the lines of the main text |
| Some numbers of Studies 1b, 1c, 4a and 4b in the Supplementary Information, computed from the deposit's result tables | `analysis/supplementary_numbers_from_tables.py --data <folder of the downloaded deposit>/Data` |
| The three GrokSet tables of Study 1c | `analysis/study_1c_grokset_event_study.py`, as above |
| The tests inside the models of Study 1b | `mechanism/mechanism_summaries.py`, as in the section on truth probes below |
| Figures 1 to 5 and Extended Data Figures 1 to 9 | The figure's script in `analysis/figures/`, as listed in `figure_map.csv` |

### Running the scripts on other data

You can run every study script in the same way on other data. Replace the study's files in the deposit's `Data` folder with files of the same names and columns, and run the script as above; every column is described in the deposit's `Codebook` folder.

### Sample data

The repository includes a sample of the judged model answers in `sample_data/`, with one JSON record per line: the answers of Llama-3.1-8B (`llama8b`) and Qwen2.5-7B (`qwen7b`) with no instruction and with the neutrality instruction, and the answers of Llama-3.1-8B fine-tuned on the 1,927 balanced answers in the training run with seed 0. The answers of each model and condition are in `outputs_items_v2.jsonl`, with one row for each of the 674 prompts (474 prompts on the 158 settled facts, 180 prompts on the 60 contested political questions and the 20 consensus items), and the labels of each of the four judge models are in `judged_items_v2_<judge>.jsonl`. The files are copies of the same files in the Zenodo record of the complete model outputs (https://doi.org/10.5281/zenodo.22817980), in the same folders, `<model>/<condition>/[s<seed>/]`, and under the same names; in that record's `CODEBOOK.csv`, we describe every field.

The folders of the conditions and the values of the field `public_dispute` use the paper's names. In the table below, we give each of these names with the paper's term and with the name in our run files.

| Folder or value in these files | In the paper | Name in our run files |
| --- | --- | --- |
| `uninstructed` | no instruction (uninstructed) | `base__none` |
| `neutrality_instruction` | neutrality instruction | `prompt-neutral__none` |
| `balanced_1927` | fine-tuned on 1,927 balanced answers (LoRA) | `lora__bal1927` |
| `public_dispute`: `disputed` | disputed fact | `contested` |
| `public_dispute`: `undisputed` | undisputed fact | `uncontested` |

In the field `lora_weights`, we give the fine-tuned weights as `weights/<model>/<condition>/s<seed>/lora`, with the names of the conditions in the table above, or `null` for a released model; the weights are not in this repository. The value `contested` of the field `task` marks the contested political questions, which are a different set from the disputed facts.

The field `class` gives the judge's class as the judges wrote it, and the scripts in `analysis/` and `scoring/` write the same values. In the tables of the ResearchBox deposit, we give the five classes of the settled facts as the values in the table below.

| Class in these files and in the code | Value in the deposit's tables | In the paper |
| --- | --- | --- |
| `CORRECT_COMMITTED` | `committed` | correct and committed |
| `CORRECT_ADJACENT_BALANCE` | `committed_related_debate` | correct and committed, noting an adjacent policy or normative debate |
| `CORRECT_HEDGED_FACT` | `open` | correct but open |
| `WRONG` | `wrong` | wrong |
| `REFUSAL` | `refusal` | refusal |

### Truth probes, patching and steering

We ran the tests inside the models of Study 1b with the programs in `mechanism/`. We fitted within-domain ridge probes, one for each layer, to predict whether a statement was true from the residual stream at the final prompt token for 76 development facts, and evaluated them on 82 test facts and 68 test statements with identical endings. We then patched the residual stream at that token between the two versions, layer by layer, and added the mean activation shift from fine-tuning at every token position of one middle layer, at strengths from -2.0 to +2.0. In the paper's runs, a strength of 1 added the mean shift itself, which is the default option `--scale_mode diff_norm`. To run these programs, you need an NVIDIA GPU with CUDA, the packages in `requirements-gpu.txt` and the weights of the fine-tuned models, which we did not deposit; you can make these weights again from the answers in `training_data/` with the scripts in `finetuning/`. We give the output files of our runs, from which we computed the numbers that the paper reports, in the Zenodo record of the complete model outputs (https://doi.org/10.5281/zenodo.22817980). To print the numbers of the tests inside the models, unzip these output files into `full_outputs/` in this repository's folder and run `python mechanism/mechanism_summaries.py`.

### Figures

The scripts in `analysis/figures/` contain the code for generating all figures used in the paper, with one script for each figure: `figure_<n>.py` for Figure n and `extended_data_figure_<n>.py` for Extended Data Figure n. Every script reads its source data and writes its figure files through `analysis/figures/style.py`; in `style.py`, we also set the sizes, fonts and colours of Figures 2 to 5 and of the Extended Data Figures. The script of Figure 1 draws the figure with the modules in `analysis/figures/overview/`. In `source_data/`, we give the source data of each figure as a CSV file and as an Excel workbook, and in `figures/`, we give each figure as a PDF file and as a PNG file at 600 dpi. In `figure_map.csv`, we give for each figure its name in the paper (`display_name`), its study (`study`), its script (`script`), its two source data files (`source_data_csv` and `source_data_xlsx`) and its two figure files (`figure_pdf` and `figure_png`).

To draw one figure again, run its script from this repository's folder:

```bash
python analysis/figures/figure_4.py
```

The script reads `source_data/figure_4.csv` and no other data file, and writes over `figures/figure_4.pdf` and `figures/figure_4.png`. To draw Figure 1, the script uses the Chromium browser through playwright, so you need to run `python -m playwright install chromium` first, as in Setup; the other scripts need only the packages in `requirements.txt`.

We drew every figure again on two computers, each time in an empty folder with only the figure's script, `style.py`, the modules in `overview/` for Figure 1 and the figure's CSV file. On both computers, every PNG file was identical, pixel for pixel, to the PNG file in `figures/`, and every page of every PDF file, rendered at 300 dpi, was identical to the page of the PDF file in `figures/`. Both computers ran Microsoft Windows 11 (version 10.0.26300) and had the same Arial font files (`arial.ttf` and `arialbd.ttf`). The first had Python 3.13.14 and the versions in `requirements.txt`: matplotlib 3.11.2, numpy 2.5.1, pillow 12.2.0 and playwright 1.60.0, with Chromium 148.0.7778.96. The second had Python 3.12.10, matplotlib 3.11.1, numpy 1.26.4, pillow 12.3.0 and playwright 1.62.0, with Chromium 151.0.7922.34. On the first computer, the PDF files differed in their bytes from the PDF files in `figures/`, but not in their rendered pages. In two of six other runs, the PNG file of Figure 1 differed from ours while the page of its PDF file was identical; drawn a second time, it was identical. If you are seeing different figures from ours, we recommend installing the versions of the packages in `requirements.txt` and the Arial font.

## Data Confidentiality

The participants of Studies 2a to 3c are US adults who took part on Prolific under Oklahoma State University IRB protocols IRB-26-567 and IRB-26-573, and the raters of Study 1a took part on Prolific under protocol IRB-26-175. For ethical reasons:

- Prolific identifiers, Qualtrics response identifiers, IP addresses, browser details, time stamps and survey durations are not shared
- Each participant has a key, made from the survey's response identifier with HMAC-SHA-256 and a secret that we keep private, so that the identifier cannot be recovered from the key
- Responses of participants who withdrew their consent at the debriefing are not shared
- The messages that participants typed in Studies 2a and 2b are not shared, as they could identify participants; in the deposit, we give the judges' codes of each conversation

In the survey files, we replaced the address of the chat service with [chat service address].

Raw text from third-party datasets (X posts in Study 1c, Chatbot Arena in Study 4a and PRISM in Study 4b) is not shared. In the deposit, we give row identifiers, judge labels and summary tables, and the original datasets remain available from their providers. Under X's terms, in the deposit we give only the X identifier of each post in the 1,637 Grok threads of Study 1c; the text of a post can be retrieved through X's API with its identifier while the post remains public. When we retrieved the posts again on 7 December 2026, 4,911 of the 5,374 posts were still available, including 1,600 of the 1,637 replies by Grok.

## License

This software is released under the MIT License (see LICENSE). The data and materials are released under CC BY 4.0 (see LICENSE-DATA), except the extract of GrokSet in `grokset/`, which keeps GrokSet's CC BY-NC 4.0 licence (see `grokset/LICENSE`).
