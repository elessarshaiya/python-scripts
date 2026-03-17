# Sprite / Icon Sheet Splitter

A simple Python tool that splits an image sheet into individual tiles.

## Files

- `split_any_sheet_en.py`
- `split_any_sheet_auto_setup_en.bat`

## What it does

This tool:
- checks if Python is installed
- checks if `pip` is available
- checks if `Pillow` is installed
- installs missing requirements if needed
- asks for the file name and tile size
- splits the image into separate `.png` files

## How to use

1. Put these files in the same folder:
   - `split_any_sheet_en.py`
   - `split_any_sheet_auto_setup_en.bat`
   - your image file (example: `icon_wing.dds`)

2. Double-click:
   - `split_any_sheet_auto_setup_en.bat`

3. Enter:
   - the file name  
     Example: `icon_wing.dds`
   - the tile size  
     Example: `32x32`

## Output

The tool will create a new folder named like this:

- `icon_wing_split`

Inside that folder, all tiles will be saved as separate `.png` files:

- `icon_wing_00_00.png`
- `icon_wing_00_01.png`
- `icon_wing_00_02.png`

## Notes

- The tool works in the folder where the `.bat` file is located.
- No fixed path such as `C:\Folder` is required.
- Output images are always saved as `.png`.
- If the image size does not divide evenly by the tile size, extra pixels are ignored.
- Blank tiles are currently not skipped automatically.

## Example

If you have:

- `icon_wing.dds`
- tile size: `32x32`

the tool will split the sheet into 32x32 pieces and save them into:

- `icon_wing_split`

## Requirements

- Windows
- Python 3
- Internet connection (only needed if Pillow must be installed automatically)

## Manual run

You can also run the script manually:

```bash
python split_any_sheet_en.py
```

Or with arguments:

```bash
python split_any_sheet_en.py icon_wing.dds 32x32
```
