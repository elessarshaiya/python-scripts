# Shaiya Data Extractor

A Python tool to analyze and extract files from different `data.sah` / `data.saf` formats used by Shaiya clients.

## What it does

- reads `data.sah`
- builds the folder tree
- writes a manifest
- extracts files from `data.saf`
- supports multiple metadata variants
- shows extraction progress
- checks suspicious DDS files

## Modes

- `analyze` -> only writes analysis files
- `tree` -> builds tree and manifest
- `extract` -> full extraction

## Output files

- `analysis.txt`
- `analysis.json`
- `tree.txt`
- `manifest.csv`
- `dds_validation.csv`
- extracted files inside `files/`

## Usage

Put these in the same folder:

- extractor `.py`
- extractor `.bat`
- `data.sah`
- `data.saf`

Then run the BAT file.

Example:

```bat
run_shaiya_data_extractor_v10_1.bat "D:\SG Shaiya EP4.5\data.sah" "D:\SG Shaiya EP4.5\data.saf" "D:\SG Shaiya EP4.5\extracted_data" extract
```

## Notes

This tool focuses on metadata parsing.  
If a client uses a new archive variant, the parser may need a new rule.
