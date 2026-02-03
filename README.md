# Astrosat Archive Automation

Python tool for automated data downloads from the [Astrosat archive](https://astrobrowse.issdc.gov.in/astro_archive/archive/Home.jsp). Supports both interactive CLI and programmatic library usage.

## Features

- **Cookie-based authentication** - Login once, reuse session (no repeated captchas)
- **Coordinate resolution** - Auto-resolve source coordinates via SIMBAD
- **Flexible instrument selection** - SXT, LAXPC, CZTI, UVIT
- **Advanced search filters** - Date ranges, time on source, search radius
- **Batch processing** - Process multiple sources from text file
- **Progress tracking** - Resume interrupted downloads
- **Dual interface** - Interactive CLI menu or Python library
- **Cross-platform** - Works on Windows, Linux, macOS

## Installation

```bash
# Clone repository
git clone https://github.com/WizardEternal/Astrosat-Automation.git
cd Astrosat-Automation

# Install dependencies
pip install -r requirements.txt
```

### Requirements

- Python 3.7+
- Chrome/Chromium browser
- selenium>=4.0.0
- webdriver-manager>=3.8.0
- astroquery>=0.4.6 (optional, for coordinate resolution)

## Quick Start

### Interactive Mode (Recommended for first-time users)

```bash
python astrosat_automation.py
```

Follow the menu:
1. **Extract cookies** - Opens Chrome, you login manually (one-time)
2. **Make links** - Select source, instruments, filters
3. **Download** - Automatically downloads all files

### Programmatic Mode

```python
from astrosat_automation import (
    astrosat_extract_cookies,
    astrosat_make_links,
    astrosat_download
)

# Step 1: Login (Chrome opens, you login once)
astrosat_extract_cookies()

# Step 2: Get download links
links = astrosat_make_links(
    source_name="GRS1915+105",
    instruments={"LAXPC": 1, "SXT": 1, "CZTI": 0, "UVLT": 0},
    filters={"time_on_source_min": "100"}
)

# Step 3: Download files
astrosat_download()
```

## Usage

### Interactive CLI

The interactive menu provides a guided workflow:

```
==========================================================
ASTROSAT AUTOMATION TOOL
==========================================================

📊 Current Status:
  ✓ Cookies found (saved: 2024-02-03T10:30:00, 1 days old)
  ✓ Links file found (150 links)

==========================================================
What would you like to do?
==========================================================
1. Extract/refresh cookies (opens Chrome - keep it open!)
2. Make download links (single source)
3. Make download links (batch mode - multiple sources)
4. Download files (uses open Chrome)
5. Show download statistics
6. Reset download progress
7. Exit (closes Chrome)
==========================================================
```

#### Interactive Prompts

When making links (option 2), you'll be prompted for:

**Source Selection:**
- Source name (e.g., "GRS1915+105")
- Search method: RA/DEC coordinates (default) or dropdown name
- Auto-resolve coordinates via SIMBAD or manual entry

**Instrument Selection:**
```
Select instruments (enter numbers, e.g., '12' for SXT+LAXPC):
  1. SXT
  2. LAXPC
  3. CZTI
  4. UVIT
Enter numbers (default=2): 12
```

**Search Filters (optional):**
- From date (DD/MM/YYYY)
- To date (DD/MM/YYYY)
- Min time on source (minutes)
- Max time on source (minutes)
- Search radius (degrees, for RA/DEC searches)

*Press Enter to skip any filter*

### Batch Processing

Process multiple sources from a text file:

**Create `sources.txt`:**
```
GRS1915+105
Cygnus X-1
Vela X-1
4U 1630-47
```

**Interactive:**
```bash
python astrosat_automation.py
# Select option 3 (batch mode)
```

**Programmatic:**
```python
from astrosat_automation import astrosat_batch_process

with open("sources.txt") as f:
    sources = [line.strip() for line in f if line.strip()]

results = astrosat_batch_process(
    source_list=sources,
    instruments={"LAXPC": 1, "SXT": 0, "CZTI": 0, "UVLT": 0},
    filters={"time_on_source_min": "100"},
    output_dir="batch_results"
)
```

Each source saves to `batch_results/{source_name}_links.json`

## Library API

### Core Functions

#### `astrosat_extract_cookies()`
Extract authentication cookies (one-time setup).

```python
from astrosat_automation import astrosat_extract_cookies

astrosat_extract_cookies()
# Chrome opens → you login manually → cookies saved
```

#### `astrosat_make_links()`
Get download links for a source.

```python
from astrosat_automation import astrosat_make_links

links = astrosat_make_links(
    source_name="GRS1915+105",           # Required
    instruments=None,                     # Optional, uses config default
    filters=None,                         # Optional, no filters
    search_method="radec",                # "radec" or "name"
    ra=None,                              # Auto-resolved if None
    dec=None,                             # Auto-resolved if None
    output_file="my_links.json"           # Optional, default is config
)
```

**Parameters:**
- `source_name` (str): Source name
- `instruments` (dict): `{"SXT": 0/1, "LAXPC": 0/1, "CZTI": 0/1, "UVLT": 0/1}`
- `filters` (dict): Optional filters (see below)
- `search_method` (str): `"radec"` (default) or `"name"`
- `ra`, `dec` (float): Coordinates (auto-resolved via SIMBAD if None)
- `output_file` (str): Where to save links

**Returns:** List of download URLs

**Filter Options:**
```python
filters = {
    "from_date": "01/01/2024",          # DD/MM/YYYY
    "to_date": "31/12/2024",            # DD/MM/YYYY
    "time_on_source_min": "100",        # Minutes
    "time_on_source_max": "1000",       # Minutes
    "search_radius": "1.0"              # Degrees (RA/DEC searches)
}
```

#### `astrosat_batch_process()`
Process multiple sources.

```python
from astrosat_automation import astrosat_batch_process

results = astrosat_batch_process(
    source_list=["GRS1915+105", "Cygnus X-1"],
    instruments={"LAXPC": 1, "SXT": 1, "CZTI": 0, "UVLT": 0},
    filters={"time_on_source_min": "100"},
    search_method="radec",
    output_dir="batch_output"
)

# Returns: {source_name: [links]}
```

#### `astrosat_download()`
Download files from links.

```python
from astrosat_automation import astrosat_download

stats = astrosat_download(
    links_file="my_links.json",  # Optional
    wait_time=5                  # Seconds per download
)

print(stats)
# {'total': 150, 'completed': 150, 'failed': 0, ...}
```

## Configuration

Edit these settings at the top of `astrosat_automation.py`:

```python
# Default instruments (1=check, 0=uncheck)
INSTRUMENTS = {
    "SXT": 0,
    "CZTI": 0,
    "LAXPC": 1,
    "UVLT": 0
}

# Search filters (leave empty to skip)
SEARCH_FILTERS = {
    "from_date": "",
    "to_date": "",
    "time_on_source_min": "",
    "time_on_source_max": "",
    "search_radius": "1.0"
}

# Download settings
DOWNLOAD_WAIT_TIME = 5  # Seconds per download
```

## How It Works

### Authentication Flow

1. **Cookie Extraction:**
   - Launches Chrome with remote debugging enabled
   - Opens Astrosat login page
   - User logs in manually (solves captcha once)
   - Script extracts all cookies including HttpOnly auth tokens
   - Cookies saved to `astrosat_cookies.json`

2. **Session Reuse:**
   - Subsequent operations attach to the same Chrome debugging session
   - Cookies remain valid (typically 7-30 days)
   - No repeated logins required

3. **Cookie Expiry:**
   - Script warns when cookies are >7 days old
   - Re-extract cookies if login fails

### Link Extraction

1. Navigate to search page
2. Fill form (source name/coordinates, instruments, filters)
3. Submit search and wait for results
4. Extract download links from all paginated results
5. Save to JSON file

### Download Process

1. Load links from JSON file
2. Open each link in new browser tab
3. Wait for download to start
4. Close tab and move to next
5. Track progress in `download_progress.json`
6. Resume capability - can stop/restart anytime

## File Outputs

- `astrosat_cookies.json` - Authentication cookies (keep private!)
- `astrosat_download_links.json` - Extracted download URLs
- `download_progress.json` - Download progress tracking
- `batch_output/` - Directory for batch processing results

## Troubleshooting

### Chrome doesn't open (Option 1)
- Close all Chrome windows completely
- Run option 1 again
- Chrome will launch with debugging enabled

### "Chrome is not running" error
- Run option 1 first to launch Chrome with debugging
- Keep Chrome open for options 2, 3, 4
- Use option 7 to exit and close Chrome properly

### Cookies expired
- Cookies typically last 7-30 days
- Warning shows when cookies are >7 days old
- Re-run option 1 to refresh cookies

### Stale element errors during pagination
- Script includes retry logic
- If errors persist, try again - pagination state may have changed

### No links found
- Check source name spelling
- Try RA/DEC search instead of dropdown
- Verify filters aren't too restrictive
- Check instrument selection

### SIMBAD coordinate resolution fails
- Enter coordinates manually when prompted
- Or use `search_method="name"` for dropdown search

## Important Notes

### Chrome Session
- **Keep Chrome open** between operations
- Script uses debugging session (localhost:9222)
- Close Chrome only via option 7 or manually

### Cookie Security
- `astrosat_cookies.json` contains auth tokens
- **Do not share** this file
- Add to `.gitignore` if tracking with git

### Rate Limiting
- Downloads wait `DOWNLOAD_WAIT_TIME` seconds each
- Increase if downloads fail
- Server may throttle rapid requests

### UVIT vs UVLT
- Display shows "UVIT" (correct name)
- Astrosat website uses field name "UVLT" (their bug)
- Script handles mapping automatically

## Example Workflows

### Single Source, Specific Date Range

```python
from astrosat_automation import astrosat_make_links, astrosat_download

# Get LAXPC data for GRS1915+105 in 2024
links = astrosat_make_links(
    source_name="GRS1915+105",
    instruments={"LAXPC": 1, "SXT": 0, "CZTI": 0, "UVLT": 0},
    filters={
        "from_date": "01/01/2024",
        "to_date": "31/12/2024",
        "time_on_source_min": "200"
    }
)

print(f"Found {len(links)} observations")
astrosat_download()
```

### Multiple Instruments, Long Observations

```python
links = astrosat_make_links(
    source_name="Cygnus X-1",
    instruments={"LAXPC": 1, "SXT": 1, "CZTI": 0, "UVLT": 0},
    filters={"time_on_source_min": "500"}  # Only long observations
)
```

### Batch Processing with Coordinate Resolution

```python
from astrosat_automation import astrosat_batch_process

sources = ["GRS1915+105", "Cyg X-1", "Sco X-1"]

results = astrosat_batch_process(
    source_list=sources,
    instruments={"LAXPC": 1, "SXT": 1, "CZTI": 0, "UVLT": 0},
    filters={"time_on_source_min": "100"},
    search_method="radec"  # Auto-resolves coordinates for each
)

for source, links in results.items():
    print(f"{source}: {len(links)} observations")
```

## Requirements Detail

- **selenium**: Browser automation
- **webdriver-manager**: Automatic ChromeDriver management
- **astroquery**: SIMBAD coordinate resolution (optional but recommended)

## Platform Support

- **Windows**: Tested on Windows 10/11
- **Linux**: Tested on Ubuntu 22.04+
- **macOS**: Tested on macOS 12+

Requires Chrome, Chromium, or Brave browser.

## Citation

If you use this tool in your research, please cite:

```
Astrosat Archive Automation Tool
https://github.com/yourusername/astrosat-automation
```

## License

MIT License - see LICENSE file

## Contributing

Issues and pull requests welcome!

## Author

Created for X-ray astronomy research workflows. Designed to streamline Astrosat data acquisition for professional astronomers.

## Acknowledgments

- Astrosat mission and ISSDC archive team
- SIMBAD database for coordinate resolution
