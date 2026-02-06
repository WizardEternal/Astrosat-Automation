#!/usr/bin/env python3
"""
Astrosat Automation Tool - All-in-One
Extracts cookies, makes links, and downloads files with progress tracking
"""

import json
import platform
import subprocess
import time
import os
import sys
import re
from pathlib import Path
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

try:
    from astroquery.simbad import Simbad
    SIMBAD_AVAILABLE = True
except ImportError:
    SIMBAD_AVAILABLE = False

# ============================================================
# CONFIGURATION - EDIT THESE SETTINGS
# ============================================================

# Query Parameters for make_links mode
QUERY_PARAMS = {
    "principal_investigator": "",
    "orbitnumber": "",
    "fromdate": "",
    "todate": "",
    "comboselect4": "grs1915+105"  # Target name
}

# Instrument Selection (1 = check, 0 = uncheck)
INSTRUMENTS = {
    "SXT": 0,
    "CZTI": 0,
    "LAXPC": 1,
    "UVLT": 0  # Note: displays as UVIT to user, but field name is UVLT
}

# Search Filters (optional - leave empty to skip)
SEARCH_FILTERS = {
    "from_date": "",           # Format: DD/MM/YYYY (Observation Date From)
    "to_date": "",             # Format: DD/MM/YYYY (Observation Date To)
    "time_on_source_min": "",  # Minimum time on source in minutes
    "time_on_source_max": "",  # Maximum time on source in minutes
    "search_radius": "1.0"     # Search radius in degrees (for RA/DEC searches)
}

# Batch Mode Settings
BATCH_MODE = {
    "enabled": False,          # Set to True to process multiple sources
    "input_file": "sources.txt",  # One source name per line
    "output_dir": "batch_output"  # Directory to save individual link files
}

# File Paths
COOKIE_FILE = "astrosat_cookies.json"
LINKS_FILE = "astrosat_download_links.json"
PROGRESS_FILE = "download_progress.json"
FAILED_LINKS_FILE = "failed_downloads.json"

# Download Settings
DOWNLOAD_DIR = "astrosat_downloads"  # Directory for downloaded files
DOWNLOAD_WAIT_TIME = 5  # Seconds to wait for each download
MAX_CONCURRENT_DOWNLOADS = 5  # Maximum simultaneous downloads

# ============================================================
# PROGRESS TRACKING
# ============================================================

def count_active_downloads(download_dir):
    """Count files currently downloading (have .crdownload extension)"""
    if not os.path.exists(download_dir):
        return 0
    
    active = 0
    for filename in os.listdir(download_dir):
        if filename.endswith('.crdownload') or filename.endswith('.tmp'):
            active += 1
    return active

class ProgressTracker:
    """Track download progress and allow resume"""
    
    def __init__(self, progress_file=PROGRESS_FILE):
        self.progress_file = progress_file
        self.data = self.load()
    
    def load(self):
        """Load existing progress"""
        if os.path.exists(self.progress_file):
            with open(self.progress_file, 'r') as f:
                return json.load(f)
        return {
            "completed": [],
            "failed": [],
            "total_links": 0,
            "started_at": None,
            "last_updated": None
        }
    
    def save(self):
        """Save current progress"""
        self.data["last_updated"] = datetime.now().isoformat()
        with open(self.progress_file, 'w') as f:
            json.dump(self.data, f, indent=2)
    
    def mark_completed(self, link):
        """Mark a link as successfully downloaded"""
        if link not in self.data["completed"]:
            self.data["completed"].append(link)
            self.save()
    
    def mark_failed(self, link, error=""):
        """Mark a link as failed"""
        failed_entry = {"link": link, "error": str(error), "timestamp": datetime.now().isoformat()}
        if failed_entry not in self.data["failed"]:
            self.data["failed"].append(failed_entry)
            self.save()
    
    def is_completed(self, link):
        """Check if link was already downloaded"""
        return link in self.data["completed"]
    
    def set_total(self, total):
        """Set total number of links"""
        self.data["total_links"] = total
        if not self.data["started_at"]:
            self.data["started_at"] = datetime.now().isoformat()
        self.save()
    
    def get_stats(self):
        """Get current statistics"""
        completed = len(self.data["completed"])
        failed = len(self.data["failed"])
        total = self.data["total_links"]
        remaining = total - completed - failed
        
        return {
            "completed": completed,
            "failed": failed,
            "remaining": remaining,
            "total": total,
            "progress_pct": (completed / total * 100) if total > 0 else 0
        }
    
    def reset(self):
        """Reset progress (start fresh)"""
        self.data = {
            "completed": [],
            "failed": [],
            "total_links": 0,
            "started_at": None,
            "last_updated": None
        }
        self.save()
        print("✓ Progress reset!")

# ============================================================
# BROWSER UTILITIES
# ============================================================

def get_chrome_path():
    """Auto-detect Chrome/Chromium browser location"""
    system = platform.system()
    
    if system == "Windows":
        paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expanduser(r"~\AppData\Local\Google\Chrome\Application\chrome.exe"),
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        ]
    elif system == "Darwin":  # Mac
        paths = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        ]
    elif system == "Linux":
        paths = [
            "/usr/bin/google-chrome",
            "/usr/bin/chromium-browser",
            "/usr/bin/chromium",
            "/usr/bin/brave-browser",
            "/snap/bin/chromium",
        ]
    else:
        return None
    
    for path in paths:
        if os.path.exists(path):
            return path
    return None

def check_debug_session(port=9222):
    """Check if Chrome is running with debugging"""
    try:
        options = Options()
        options.add_experimental_option("debuggerAddress", f"localhost:{port}")
        driver = webdriver.Chrome(options=options)
        driver.quit()
        return True
    except:
        return False

def launch_chrome_debugging(chrome_path, port=9222):
    """Launch Chrome with debugging enabled in a separate profile"""
    try:
        # Use a separate profile to avoid conflicts with user's normal Chrome
        if platform.system() == "Windows":
            debug_profile = os.path.expanduser(r"~\AppData\Local\Temp\chrome-debug-astrosat")
        else:
            debug_profile = "/tmp/chrome-debug-astrosat"
        
        subprocess.Popen([
            chrome_path,
            f"--remote-debugging-port={port}",
            f"--user-data-dir={debug_profile}",
            "--no-first-run",
            "--no-default-browser-check"
        ])
        print(f"✓ Launched Chrome with debugging on port {port}")
        print("⏳ Waiting for Chrome to fully start...")
        time.sleep(5)  # Give Chrome time to fully start
        return True
    except Exception as e:
        print(f"✗ Error: {e}")
        return False

# ============================================================
# COOKIE MANAGEMENT
# ============================================================

def extract_cookies(port=9222):
    """Extract cookies from running Chrome"""
    options = Options()
    options.add_experimental_option("debuggerAddress", f"localhost:{port}")
    
    try:
        driver = webdriver.Chrome(options=options)
        
        current_url = driver.current_url
        
        # Verify we're on the right domain
        if "astrobrowse.issdc.gov.in" not in current_url:
            print(f"\n⚠️  Warning: You're currently on: {current_url}")
            print("Navigating back to Astrosat...")
            driver.get("https://astrobrowse.issdc.gov.in/astro_archive/archive/Home.jsp")
            time.sleep(2)
            current_url = driver.current_url
        
        # Get all cookies
        all_cookies = driver.get_cookies()
        
        # Filter to only Astrosat domain cookies
        astrosat_cookies = [
            cookie for cookie in all_cookies 
            if 'astrobrowse.issdc.gov.in' in cookie.get('domain', '')
        ]
        
        if not astrosat_cookies:
            print("\n✗ No Astrosat cookies found!")
            print("Make sure you're logged in to astrobrowse.issdc.gov.in")
            driver.quit()
            return False
        
        # Check if we have auth cookies (HttpOnly ones are usually auth tokens)
        httponly_count = sum(1 for c in astrosat_cookies if c.get('httpOnly', False))
        
        if httponly_count == 0:
            print("\n⚠️  Warning: No HttpOnly cookies found!")
            print("You might not be logged in properly.")
            response = input("Save cookies anyway? (y/n): ").strip().lower()
            if response != 'y':
                driver.quit()
                return False
        
        # Save cookies
        data = {
            "url": current_url,
            "domain": "astrobrowse.issdc.gov.in",
            "timestamp": datetime.now().isoformat(),
            "cookies": astrosat_cookies
        }
        
        with open(COOKIE_FILE, 'w') as f:
            json.dump(data, f, indent=2)
        
        driver.quit()
        
        print(f"\n✓ Extracted {len(astrosat_cookies)} cookies")
        print(f"  🔒 HttpOnly (auth): {httponly_count}")
        print(f"✓ Saved to: {COOKIE_FILE}")
        
        return True
        
    except Exception as e:
        print(f"✗ Error: {e}")
        return False

def load_cookies_into_driver(driver):
    """Load saved cookies into driver"""
    try:
        with open(COOKIE_FILE, 'r') as f:
            data = json.load(f)
        
        cookies = data['cookies']
        
        # Check cookie age
        if 'timestamp' in data:
            cookie_time = datetime.fromisoformat(data['timestamp'])
            age_days = (datetime.now() - cookie_time).days
            
            if age_days > 7:
                print(f"⚠️  Cookies are {age_days} days old - they may have expired")
                print("   If login fails, run: python astrosat_automation.py extract_cookies")
        
        driver.get("https://astrobrowse.issdc.gov.in/astro_archive/archive/Home.jsp")
        time.sleep(2)
        
        for cookie in cookies:
            try:
                if 'sameSite' in cookie and cookie['sameSite'] not in ['Strict', 'Lax', 'None']:
                    del cookie['sameSite']
                if 'expiry' in cookie:
                    cookie['expiry'] = int(cookie['expiry'])
                driver.add_cookie(cookie)
            except:
                pass
        
        driver.refresh()
        time.sleep(2)
        
        return True
        
    except:
        return False

# ============================================================
# CAPTCHA LOGIN (FALLBACK)
# ============================================================

# ============================================================
# SOURCE NAME AND COORDINATE RESOLUTION
# ============================================================

def resolve_coordinates(source_name):
    """
    Resolve RA/DEC coordinates for a source name using SIMBAD
    Returns: (ra, dec) tuple or (None, None) if failed
    """
    if not SIMBAD_AVAILABLE:
        print("⚠️  astroquery not installed. Install with: pip install astroquery")
        return None, None
    
    try:
        print(f"🔍 Resolving coordinates for '{source_name}'...")
        
        # Configure SIMBAD to return coordinates
        custom_simbad = Simbad()
        custom_simbad.add_votable_fields('ra(d)', 'dec(d)')
        
        result = custom_simbad.query_object(source_name)
        
        if result is None or len(result) == 0:
            print(f"✗ Could not find source '{source_name}' in SIMBAD")
            return None, None
        
        # SIMBAD returns RA/DEC in degrees in columns 'ra' and 'dec'
        ra = float(result['ra'][0])
        dec = float(result['dec'][0])
        
        print(f"✓ Found: RA={ra:.4f}°, DEC={dec:.4f}°")
        return ra, dec
        
    except Exception as e:
        print(f"✗ Error resolving coordinates: {e}")
        return None, None

def get_source_info_interactive():
    """
    Interactively get source information from user
    Returns: dict with source info and search method
    """
    print("\n" + "="*60)
    print("SOURCE SELECTION")
    print("="*60)
    
    # Show current default
    current_name = QUERY_PARAMS.get("comboselect4", "")
    if current_name:
        print(f"\nCurrent target: {current_name}")
        use_default = input("Use this target? (y/n, default=y): ").strip().lower()
        
        if use_default == 'n':
            source_name = input("Enter new source name: ").strip()
        else:
            source_name = current_name
    else:
        source_name = input("Enter source name: ").strip()
    
    if not source_name:
        print("✗ No source name provided")
        return None
    
    # Ask about search method
    print(f"\nHow to search for '{source_name}'?")
    print("1. By RA/DEC coordinates")
    print("2. By name (using dropdown)")
    
    method = input("Enter choice (1/2, default=1): ").strip()
    
    result = {
        "source_name": source_name,
        "search_method": "radec" if method != "2" else "name",
        "ra": None,
        "dec": None
    }
    
    if result["search_method"] == "radec":
        # Ask if they want to auto-resolve or manual entry
        print(f"\nResolve coordinates for '{source_name}'?")
        print("1. Auto-resolve from SIMBAD")
        print("2. Enter manually")
        
        resolve_choice = input("Enter choice (1/2, default=1): ").strip()
        
        if resolve_choice == "2":
            # Manual entry
            ra = input("Enter RA (e.g., 299.590 or 19:58:21.7): ").strip()
            dec = input("Enter DEC (e.g., 35.202 or +35:12:05.8): ").strip()
            result["ra"] = ra
            result["dec"] = dec
            print(f"✓ Using RA={ra}, DEC={dec}")
        else:
            # Auto-resolve
            ra, dec = resolve_coordinates(source_name)
            if ra is None or dec is None:
                print("⚠️  Coordinate resolution failed. Please enter manually:")
                ra = input("Enter RA: ").strip()
                dec = input("Enter DEC: ").strip()
            
            result["ra"] = ra
            result["dec"] = dec
    
    # Ask about instruments
    print("\n" + "="*60)
    print("INSTRUMENT SELECTION")
    print("="*60)
    print("Select instruments (enter numbers, e.g., '12' for SXT+LAXPC):")
    print("  1. SXT")
    print("  2. LAXPC")
    print("  3. CZTI")
    print("  4. UVIT")
    
    # Build default string (map display names to field names)
    inst_display = ["SXT", "LAXPC", "CZTI", "UVIT"]
    inst_fields = ["SXT", "LAXPC", "CZTI", "UVLT"]  # UVLT is the actual field name!
    default_nums = "".join([str(i+1) for i, field in enumerate(inst_fields) if INSTRUMENTS.get(field, 0) == 1])
    
    response = input(f"Enter numbers (default={default_nums}): ").strip()
    if not response:
        response = default_nums
    
    instruments = {field: 0 for field in inst_fields}
    for char in response:
        if char.isdigit() and 1 <= int(char) <= 4:
            instruments[inst_fields[int(char)-1]] = 1
    
    result["instruments"] = instruments
    
    # Ask about filters
    print("\n" + "="*60)
    print("SEARCH FILTERS (optional)")
    print("="*60)
    print("Press Enter to skip any filter")
    
    filters = {}
    
    from_date = input("From date (DD/MM/YYYY): ").strip()
    if from_date:
        filters["from_date"] = from_date
    
    to_date = input("To date (DD/MM/YYYY): ").strip()
    if to_date:
        filters["to_date"] = to_date
    
    time_min = input("Min time on source (minutes): ").strip()
    if time_min:
        filters["time_on_source_min"] = time_min
    
    time_max = input("Max time on source (minutes): ").strip()
    if time_max:
        filters["time_on_source_max"] = time_max
    
    if result["search_method"] == "radec":
        radius = input(f"Search radius (degrees, default=1.0): ").strip()
        filters["search_radius"] = radius if radius else "1.0"
    
    result["filters"] = filters
    
    return result

# ============================================================
# PROGRAMMABLE API - Use these functions when importing as module
# ============================================================

def astrosat_extract_cookies(chrome_path=None):
    """
    Extract cookies from Chrome session
    
    Usage:
        from astrosat_automation import astrosat_extract_cookies
        astrosat_extract_cookies()
    
    Returns:
        bool: True if successful
    """
    if chrome_path is None:
        chrome_path = get_chrome_path()
    
    if not chrome_path:
        raise Exception("Chrome not found")
    
    return extract_cookies_mode()

def astrosat_make_links(source_name, instruments=None, filters=None, 
                        search_method="radec", ra=None, dec=None,
                        output_file=None):
    """
    Extract download links for a source programmatically
    
    Args:
        source_name: Name of source (e.g., "GRS1915+105")
        instruments: Dict like {"SXT": 1, "LAXPC": 1, "CZTI": 0, "UVLT": 0}
        filters: Dict like {"from_date": "01/01/2024", "to_date": "31/12/2024", ...}
        search_method: "radec" or "name"
        ra: RA coordinate (if search_method="radec")
        dec: DEC coordinate (if search_method="radec")
        output_file: Path to save links (default: astrosat_download_links.json)
    
    Usage:
        from astrosat_automation import astrosat_make_links
        
        links = astrosat_make_links(
            source_name="GRS1915+105",
            instruments={"LAXPC": 1, "SXT": 1, "CZTI": 0, "UVLT": 0},
            filters={"time_on_source_min": "100"},
            search_method="radec"
        )
    
    Returns:
        list: Download links
    """
    global LINKS_FILE
    
    # Set output file
    if output_file:
        original_file = LINKS_FILE
        LINKS_FILE = output_file
    
    # Build source_info
    source_info = {
        "source_name": source_name,
        "search_method": search_method,
        "ra": ra,
        "dec": dec,
        "instruments": instruments or INSTRUMENTS,
        "filters": filters or {}
    }
    
    # Auto-resolve coordinates if needed
    if search_method == "radec" and (ra is None or dec is None):
        ra, dec = resolve_coordinates(source_name)
        source_info["ra"] = ra
        source_info["dec"] = dec
    
    try:
        links = make_links_with_info(source_info)
        return links
    finally:
        if output_file:
            LINKS_FILE = original_file

def astrosat_batch_process(source_list, instruments=None, filters=None,
                          search_method="radec", output_dir="batch_output"):
    """
    Process multiple sources programmatically
    
    Args:
        source_list: List of source names
        instruments: Dict for all sources
        filters: Dict for all sources
        search_method: "radec" or "name"
        output_dir: Directory to save individual link files
    
    Usage:
        from astrosat_automation import astrosat_batch_process
        
        sources = ["GRS1915+105", "Cygnus X-1", "Vela X-1"]
        results = astrosat_batch_process(
            source_list=sources,
            instruments={"LAXPC": 1, "SXT": 0, "CZTI": 0, "UVLT": 0},
            filters={"time_on_source_min": "100"}
        )
    
    Returns:
        dict: {source_name: links_list}
    """
    os.makedirs(output_dir, exist_ok=True)
    results = {}
    
    for source_name in source_list:
        print(f"\nProcessing: {source_name}")
        
        safe_name = source_name.replace(" ", "_").replace("+", "plus")
        output_file = os.path.join(output_dir, f"{safe_name}_links.json")
        
        try:
            links = astrosat_make_links(
                source_name=source_name,
                instruments=instruments,
                filters=filters,
                search_method=search_method,
                output_file=output_file
            )
            results[source_name] = links
            print(f"✓ {len(links)} links saved to {output_file}")
        except Exception as e:
            print(f"✗ Error: {e}")
            results[source_name] = []
    
    return results

def astrosat_download(links_file=None, wait_time=5):
    """
    Download files from links
    
    Args:
        links_file: Path to links JSON file (default: astrosat_download_links.json)
        wait_time: Seconds to wait per download
    
    Usage:
        from astrosat_automation import astrosat_download
        astrosat_download(links_file="my_links.json", wait_time=10)
    
    Returns:
        dict: Download statistics
    """
    global LINKS_FILE, DOWNLOAD_WAIT_TIME
    
    if links_file:
        original_file = LINKS_FILE
        LINKS_FILE = links_file
    
    original_wait = DOWNLOAD_WAIT_TIME
    DOWNLOAD_WAIT_TIME = wait_time
    
    try:
        download_links()
        tracker = ProgressTracker()
        return tracker.get_stats()
    finally:
        if links_file:
            LINKS_FILE = original_file
        DOWNLOAD_WAIT_TIME = original_wait

# ============================================================
# INTERACTIVE MODE FUNCTIONS
# ============================================================

# ============================================================
# BATCH MODE
# ============================================================

def batch_process_sources():
    """Process multiple sources from a text file"""
    print("\n" + "="*60)
    print("BATCH MODE - MULTIPLE SOURCES")
    print("="*60)
    
    input_file = input(f"Source file (default={BATCH_MODE['input_file']}): ").strip()
    if not input_file:
        input_file = BATCH_MODE['input_file']
    
    if not os.path.exists(input_file):
        print(f"✗ File not found: {input_file}")
        return
    
    # Read sources
    with open(input_file, 'r') as f:
        sources = [line.strip() for line in f if line.strip()]
    
    print(f"Found {len(sources)} sources")
    
    # Create output directory
    output_dir = BATCH_MODE['output_dir']
    os.makedirs(output_dir, exist_ok=True)
    
    # Get common settings
    print("\nUse same settings for all sources?")
    print("1. Yes - ask once, apply to all")
    print("2. No - ask for each source")
    
    batch_mode = input("Choice (1/2, default=1): ").strip()
    use_common = batch_mode != "2"
    
    common_settings = None
    if use_common:
        print("\nEnter settings for all sources:")
        common_settings = get_source_info_interactive()
        if not common_settings:
            return
    
    # Process each source
    for idx, source_name in enumerate(sources, 1):
        print("\n" + "="*60)
        print(f"Processing {idx}/{len(sources)}: {source_name}")
        print("="*60)
        
        if use_common:
            # Use common settings but update source name
            source_info = common_settings.copy()
            source_info["source_name"] = source_name
            
            # Re-resolve coordinates if using radec
            if source_info["search_method"] == "radec":
                ra, dec = resolve_coordinates(source_name)
                if ra and dec:
                    source_info["ra"] = ra
                    source_info["dec"] = dec
                else:
                    print(f"⚠️  Could not resolve {source_name}, skipping...")
                    continue
        else:
            # Ask for each source
            QUERY_PARAMS["comboselect4"] = source_name
            source_info = get_source_info_interactive()
            if not source_info:
                continue
        
        # Set output file for this source
        safe_name = source_name.replace(" ", "_").replace("+", "plus")
        output_file = os.path.join(output_dir, f"{safe_name}_links.json")
        
        # Temporarily override LINKS_FILE
        global LINKS_FILE
        original_links_file = LINKS_FILE
        LINKS_FILE = output_file
        
        # Run make_links
        try:
            links = make_links_with_info(source_info)
            print(f"✓ {len(links)} links saved to {output_file}")
        except Exception as e:
            print(f"✗ Error processing {source_name}: {e}")
        finally:
            LINKS_FILE = original_links_file
    
    print("\n" + "="*60)
    print("BATCH PROCESSING COMPLETE")
    print("="*60)
    print(f"Output directory: {output_dir}")

def make_links_with_info(source_info):
    """Make links using provided source_info (for batch mode)"""
    # Reuse debugging Chrome
    options = Options()
    options.add_experimental_option("debuggerAddress", "localhost:9222")
    driver = webdriver.Chrome(options=options)
    all_links = []
    
    try:
        # Navigate to search
        print("\n🔍 Navigating to search page...")
        driver.get("https://astrobrowse.issdc.gov.in/astro_archive/archive/Search.jsp")
        WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.NAME, "principal_investigator")))
        
        # Use same form filling logic as make_links
        print("📝 Filling search form...")
        
        # Apply source info (same logic as in make_links)
        if source_info["search_method"] == "radec" and source_info["ra"] and source_info["dec"]:
            print(f"  Using coordinates: RA={source_info['ra']}, DEC={source_info['dec']}")
            try:
                driver.find_element(By.NAME, "RA").send_keys(source_info["ra"])
                driver.find_element(By.NAME, "DEC").send_keys(source_info["dec"])
                
                filters = source_info.get("filters", {})
                if "search_radius" in filters:
                    try:
                        driver.find_element(By.NAME, "radius").send_keys(filters["search_radius"])
                    except:
                        pass
            except Exception as e:
                print(f"  ⚠️  Could not fill RA/DEC fields: {e}")
        else:
            print(f"  Using source name: {source_info['source_name']}")
            try:
                dropdown = driver.find_element(By.ID, "comboselect4")
                options_list = dropdown.find_elements(By.TAG_NAME, "option")
                user_input = source_info['source_name'].lower().replace(" ", "")
                for option in options_list:
                    if user_input == option.text.lower().replace(" ", ""):
                        option.click()
                        break
            except Exception as e:
                print(f"  ⚠️  Could not select source: {e}")
        
        # Apply instruments
        instruments_to_use = source_info.get("instruments", INSTRUMENTS)
        for instrument, should_check in instruments_to_use.items():
            checkbox = driver.find_element(By.NAME, instrument)
            if checkbox.is_selected() != bool(should_check):
                checkbox.click()
        
        # Apply filters (same as make_links)
        if "filters" in source_info:
            filters = source_info["filters"]
            if "from_date" in filters and filters["from_date"]:
                try:
                    driver.find_element(By.NAME, "fromdate").send_keys(filters["from_date"])
                except:
                    pass
            if "to_date" in filters and filters["to_date"]:
                try:
                    driver.find_element(By.NAME, "todate").send_keys(filters["to_date"])
                except:
                    pass
            if "time_on_source_min" in filters and filters["time_on_source_min"]:
                try:
                    driver.find_element(By.NAME, "gt_srctime").send_keys(filters["time_on_source_min"])
                except:
                    pass
            if "time_on_source_max" in filters and filters["time_on_source_max"]:
                try:
                    driver.find_element(By.NAME, "lt_srctime").send_keys(filters["time_on_source_max"])
                except:
                    pass
        
        # Submit and extract (rest is same as make_links)
        print("🚀 Submitting search...")
        driver.find_element(By.XPATH, '//input[@name="Action" and @value="Start Search"]').click()
        WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, "tblMain")))
        
        # Extract links (pagination logic same as make_links)
        print("\n📥 Extracting links...")
        page_number = 1
        while True:
            print(f"  Page {page_number}...", end=" ")
            links = extract_links_from_page(driver, page_number)
            
            if not links:
                print("No more links")
                break
            
            all_links.extend(links)
            
            # Save progress
            with open(LINKS_FILE, 'w') as f:
                json.dump(all_links, f, indent=2)
            
            # Try next page
            start_index = page_number * 25 + 1
            next_page_number = page_number + 1
            getmaindata_call = f"getmaindata('{start_index}', '{next_page_number}', 'instrument', 'asc', 1, 5)"
            
            # Save current state
            try:
                old_first_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
            except:
                old_first_orbit = None
            
            try:
                driver.execute_script(getmaindata_call)
            except:
                break
            
            # Wait for page to change (30 sec timeout)
            page_changed = False
            for attempt in range(30):
                time.sleep(1)
                try:
                    rows = driver.find_elements(By.XPATH, "//tr[@id='element_tr']")
                    if len(rows) == 0:
                        break
                    
                    new_first_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
                    if new_first_orbit != old_first_orbit:
                        page_changed = True
                        break
                except:
                    continue
            
            if not page_changed:
                break
            
            # Re-sort after pagination
            try:
                sort_button = driver.find_element(By.XPATH, "//td[@data-content='Orbit Number']//img[@src='../archive/images/up_arrow.png']")
                sort_button.click()
            except:
                pass
            
            # Wait for sort (30 sec timeout)
            initial_first_orbit = None
            try:
                initial_first_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
            except:
                pass
            
            for attempt in range(30):
                time.sleep(1)
                try:
                    current_first_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
                    if initial_first_orbit and current_first_orbit != initial_first_orbit:
                        break
                except:
                    continue
            
            page_number += 1
        
        # Deduplicate before returning
        all_links = list(set(all_links))
        return all_links
    
    except Exception as e:
        print(f"✗ Error: {e}")
        return []

# ============================================================
# LINK EXTRACTION
# ============================================================

def extract_links_from_page(driver, page_number):
    """Extract download links from current page"""
    images = driver.find_elements(By.XPATH, "//img[contains(@class, 'ttooltip')]")
    
    download_links = []
    for img in images:
        onclick_attr = img.get_attribute("onclick")
        if onclick_attr:
            match = re.search(r"window\.open\('(downloadtar\.jsp\?[^']+)'", onclick_attr)
            if match:
                relative_url = match.group(1)
                if "level=level1" in relative_url:
                    full_url = f"https://astrobrowse.issdc.gov.in/astro_archive/archive/{relative_url}"
                    download_links.append(full_url)
    
    if download_links:
        print(f"  Found {len(download_links)} links on page {page_number}")
    return download_links

def make_links(interactive=True):
    """Extract all download links from Astrosat archive"""
    print("\n" + "="*60)
    print("MAKING LINKS")
    print("="*60)
    
    # Get source information if interactive
    source_info = None
    if interactive:
        source_info = get_source_info_interactive()
        if source_info is None:
            print("✗ Source selection cancelled")
            return []
    
    # Reuse the debugging Chrome where user logged in
    options = Options()
    options.add_experimental_option("debuggerAddress", "localhost:9222")
    driver = webdriver.Chrome(options=options)
    all_links = []
    
    try:
        # Already logged in via debugging session, just navigate to search
        print("\n🔍 Navigating to search page...")
        driver.get("https://astrobrowse.issdc.gov.in/astro_archive/archive/Search.jsp")
        WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.NAME, "principal_investigator")))
        
        # Fill query form
        print("📝 Filling search form...")
        
        # Handle source name/coordinates based on source_info
        if source_info:
            if source_info["search_method"] == "radec" and source_info["ra"] and source_info["dec"]:
                # Use RA/DEC coordinates
                print(f"  Using coordinates: RA={source_info['ra']}, DEC={source_info['dec']}")
                try:
                    driver.find_element(By.NAME, "RA").send_keys(source_info["ra"])
                    driver.find_element(By.NAME, "DEC").send_keys(source_info["dec"])
                    
                    # Add search radius if provided
                    filters = source_info.get("filters", {})
                    if "search_radius" in filters:
                        try:
                            driver.find_element(By.NAME, "radius").send_keys(filters["search_radius"])
                        except:
                            pass
                except Exception as e:
                    print(f"  ⚠️  Could not fill RA/DEC fields: {e}")
            else:
                # Use dropdown with source name
                print(f"  Using source name: {source_info['source_name']}")
                try:
                    dropdown = driver.find_element(By.ID, "comboselect4")
                    options = dropdown.find_elements(By.TAG_NAME, "option")
                    user_input = source_info['source_name'].lower().replace(" ", "")
                    match_found = False
                    for option in options:
                        if user_input == option.text.lower().replace(" ", ""):
                            option.click()
                            match_found = True
                            break
                    if not match_found:
                        print(f"  ⚠️  Source '{source_info['source_name']}' not found in dropdown")
                except Exception as e:
                    print(f"  ⚠️  Could not select source from dropdown: {e}")
        
        # Fill other query parameters
        for field_name, value in QUERY_PARAMS.items():
            if field_name == "comboselect4" and source_info:
                # Already handled above
                continue
            # Skip gt_srctime and lt_srctime if filters will be applied
            if field_name in ["gt_srctime", "lt_srctime"] and source_info and "filters" in source_info:
                if source_info["filters"].get("time_on_source_min") or source_info["filters"].get("time_on_source_max"):
                    continue
            else:
                try:
                    driver.find_element(By.NAME, field_name).send_keys(value)
                except:
                    pass  # Field might not exist or already filled
        
        # Select instruments
        instruments_to_use = source_info.get("instruments", INSTRUMENTS) if source_info else INSTRUMENTS
        # Map UVLT to UVIT for display
        display_names = {k: "UVIT" if k == "UVLT" else k for k in instruments_to_use.keys()}
        selected = ', '.join([display_names[k] for k, v in instruments_to_use.items() if v == 1])
        print(f"  Instruments: {selected}")
        for instrument, should_check in instruments_to_use.items():
            checkbox = driver.find_element(By.NAME, instrument)
            if checkbox.is_selected() != bool(should_check):
                checkbox.click()
        
        # Apply search filters
        if source_info and "filters" in source_info:
            filters = source_info["filters"]
            
            if "from_date" in filters and filters["from_date"]:
                try:
                    driver.find_element(By.NAME, "fromdate").send_keys(filters["from_date"])
                except:
                    pass
            
            if "to_date" in filters and filters["to_date"]:
                try:
                    driver.find_element(By.NAME, "todate").send_keys(filters["to_date"])
                except:
                    pass
            
            if "time_on_source_min" in filters and filters["time_on_source_min"]:
                try:
                    driver.find_element(By.NAME, "gt_srctime").send_keys(filters["time_on_source_min"])
                except:
                    pass
            
            if "time_on_source_max" in filters and filters["time_on_source_max"]:
                try:
                    driver.find_element(By.NAME, "lt_srctime").send_keys(filters["time_on_source_max"])
                except:
                    pass
        
        # Submit search
        print("🚀 Submitting search...")
        driver.find_element(By.XPATH, '//input[@name="Action" and @value="Start Search"]').click()
        WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, "tblMain")))
        
        # Sort by orbit number
        print("📊 Sorting by Orbit Number...")
        for retry in range(3):
            try:
                sort_button = driver.find_element(By.XPATH, "//td[@data-content='Orbit Number']//img[@src='../archive/images/up_arrow.png']")
                sort_button.click()
                break
            except:
                if retry == 2:
                    raise
                time.sleep(1)
        
        initial_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
        time.sleep(2)
        
        # Wait for sort to complete
        for _ in range(30):
            time.sleep(1)
            try:
                current_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
                if current_orbit != initial_orbit:
                    break
            except:
                continue  # Element stale, try again
        
        # Extract links from all pages
        print("\n📥 Extracting links from pages...")
        page_number = 1
        
        while True:
            print(f"  Page {page_number}...", end=" ")
            links = extract_links_from_page(driver, page_number)
            
            if not links:
                print("No more links")
                break
            
            all_links.extend(links)
            
            # Save progress after each page
            with open(LINKS_FILE, 'w') as f:
                json.dump(all_links, f, indent=2)
            
            # Try to go to next page
            start_index = page_number * 25 + 1
            next_page_number = page_number + 1
            getmaindata_call = f"getmaindata('{start_index}', '{next_page_number}', 'instrument', 'asc', 1, 5)"
            
            # Save current state before pagination
            try:
                old_first_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
            except:
                old_first_orbit = None
            
            try:
                driver.execute_script(getmaindata_call)
            except:
                print("Last page reached")
                break
            
            # Wait for page to change (check every second, 30 sec timeout)
            page_changed = False
            for attempt in range(30):
                time.sleep(1)
                try:
                    rows = driver.find_elements(By.XPATH, "//tr[@id='element_tr']")
                    if len(rows) == 0:
                        print("No more results (blank page)")
                        break
                    
                    new_first_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
                    if new_first_orbit != old_first_orbit:
                        page_changed = True
                        break
                except:
                    continue
            
            if not page_changed:
                break
            
            # Re-sort by orbit number after pagination
            print("Sorting...", end=" ")
            for retry in range(3):
                try:
                    sort_button = driver.find_element(By.XPATH, "//td[@data-content='Orbit Number']//img[@src='../archive/images/up_arrow.png']")
                    sort_button.click()
                    break
                except:
                    if retry == 2:
                        raise
                    time.sleep(1)
            
            # Wait for sort to complete (check every second, 30 sec timeout)
            initial_first_orbit = None
            try:
                initial_first_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
            except:
                pass
            
            sort_completed = False
            for attempt in range(30):
                time.sleep(1)
                try:
                    current_first_orbit = driver.find_element(By.XPATH, "(//tr[@id='element_tr'])[1]/td[8]").text
                    if initial_first_orbit and current_first_orbit != initial_first_orbit:
                        sort_completed = True
                        break
                except:
                    continue
            
            page_number += 1
        
        # Save all links (deduplicated)
        all_links = list(set(all_links))  # Remove duplicates
        with open(LINKS_FILE, 'w') as f:
            json.dump(all_links, f, indent=2)
        
        print(f"\n✓ Extracted {len(all_links)} unique links")
        print(f"✓ Saved to: {LINKS_FILE}")
        
        return all_links
    
    except Exception as e:
        print(f"✗ Error: {e}")
        return []

# ============================================================
# DOWNLOAD FILES
# ============================================================

def download_links():
    """Download files from links with progress tracking"""
    print("\n" + "="*60)
    print("DOWNLOADING FILES")
    print("="*60)
    
    # Load links
    if not os.path.exists(LINKS_FILE):
        print(f"✗ Links file not found: {LINKS_FILE}")
        print("  Run in 'make_links' mode first!")
        return
    
    with open(LINKS_FILE, 'r') as f:
        all_links = json.load(f)
    
    # Initialize progress tracker
    tracker = ProgressTracker()
    tracker.set_total(len(all_links))
    
    # Show current progress
    stats = tracker.get_stats()
    print(f"\n📊 Progress Status:")
    print(f"  Total links: {stats['total']}")
    print(f"  Completed: {stats['completed']}")
    print(f"  Failed: {stats['failed']}")
    print(f"  Remaining: {stats['remaining']}")
    print(f"  Progress: {stats['progress_pct']:.1f}%")
    
    if stats['remaining'] == 0:
        print("\n✓ All downloads already completed!")
        return
    
    # Reuse the debugging Chrome where user logged in
    # Ensure download directory exists
    download_dir = os.path.abspath("astrosat_downloads")
    os.makedirs(download_dir, exist_ok=True)
    
    print(f"\n📁 Download directory: {download_dir}")
    
    options = Options()
    options.add_experimental_option("debuggerAddress", "localhost:9222")
    
    try:
        driver = webdriver.Chrome(options=options)
        # Verify session is valid
        driver.current_url
        
        # Set download directory using Chrome DevTools Protocol
        driver.execute_cdp_cmd("Page.setDownloadBehavior", {
            "behavior": "allow",
            "downloadPath": download_dir
        })
        print(f"✓ Download directory configured")
        
    except Exception as e:
        if "invalid session id" in str(e).lower() or "chrome not reachable" in str(e).lower():
            print("\n✗ Chrome is not running or session lost!")
            print("  Run option 1 to start Chrome and login.")
            return
        else:
            raise
    
    try:
        # Already logged in via debugging session
        print(f"\n📥 Starting downloads ({stats['remaining']} remaining)...")
        
        download_count = 0
        for index, link in enumerate(all_links, 1):
            # Skip already completed
            if tracker.is_completed(link):
                continue
            
            # Periodic cleanup every 50 downloads to prevent memory issues
            if download_count > 0 and download_count % 50 == 0:
                print(f"\n🔄 Periodic cleanup (after {download_count} downloads)...")
                try:
                    # Navigate to home to clear any popups/dialogs
                    driver.get("https://astrobrowse.issdc.gov.in/astro_archive/archive/Home.jsp")
                    time.sleep(2)
                except:
                    pass
            
            print(f"\n[{index}/{len(all_links)}] Downloading...")
            print(f"  Link: {link}")
            
            # Wait until we have fewer than MAX_CONCURRENT_DOWNLOADS active
            while True:
                active = count_active_downloads(download_dir)
                if active < MAX_CONCURRENT_DOWNLOADS:
                    print(f"  Active downloads: {active}/{MAX_CONCURRENT_DOWNLOADS}")
                    break
                else:
                    print(f"  Waiting... ({active}/{MAX_CONCURRENT_DOWNLOADS} active downloads)", end='\r')
                    time.sleep(2)
            
            try:
                # Navigate directly to download link (no popup needed)
                driver.get(link)
                
                # Wait a bit for download to start
                time.sleep(2)
                
                # Go back to main page
                driver.get("https://astrobrowse.issdc.gov.in/astro_archive/archive/Home.jsp")
                
                # Mark as completed
                tracker.mark_completed(link)
                download_count += 1
                
                # Show progress
                stats = tracker.get_stats()
                print(f"  ✓ Triggered! Progress: {stats['completed']}/{stats['total']} ({stats['progress_pct']:.1f}%)")
                
            except Exception as e:
                error_msg = str(e)
                
                # Check for session errors
                if "invalid session id" in error_msg.lower():
                    print(f"\n✗ Chrome session lost (browser closed or crashed)")
                    print(f"  Progress saved. Run download again to resume.")
                    break
                
                print(f"  ✗ Failed: {e}")
                tracker.mark_failed(link, str(e))
        
        # Wait for all remaining downloads to complete
        print(f"\n⏳ Waiting for all downloads to complete...")
        while True:
            active = count_active_downloads(download_dir)
            if active == 0:
                break
            print(f"  {active} downloads still in progress...", end='\r')
            time.sleep(3)
        
        print("\n✓ All downloads completed!")
        
        # Final summary
        stats = tracker.get_stats()
        print("\n" + "="*60)
        print("DOWNLOAD SUMMARY")
        print("="*60)
        print(f"✓ Completed: {stats['completed']}/{stats['total']}")
        print(f"✗ Failed: {stats['failed']}")
        print(f"Progress: {stats['progress_pct']:.1f}%")
        
        if stats['failed'] > 0:
            print(f"\nFailed downloads saved to: {PROGRESS_FILE}")
            print("You can retry failed downloads by running again.")
    
    except Exception as e:
        print(f"✗ Error: {e}")

# ============================================================
# COOKIE EXTRACTION MODE
# ============================================================

def extract_cookies_mode():
    """Interactive cookie extraction"""
    print("\n" + "="*60)
    print("COOKIE EXTRACTION")
    print("="*60)
    
    chrome_path = get_chrome_path()
    if not chrome_path:
        print("\n✗ Could not find Chrome")
        return False
    
    print(f"\n✓ Found browser: {chrome_path}")
    
    # Always launch fresh Chrome
    print("\n📌 Close Chrome completely, then press Enter...")
    input()
    if not launch_chrome_debugging(chrome_path):
        return False
    
    # Connect to Chrome and navigate to login page
    print("\n🌐 Opening Astrosat login page...")
    try:
        options = Options()
        options.add_experimental_option("debuggerAddress", "localhost:9222")
        driver = webdriver.Chrome(options=options)
        
        # Navigate directly to the login page
        driver.get("https://astrobrowse.issdc.gov.in/astro_archive/archive/Home.jsp")
        time.sleep(2)
        
        # Don't quit! Leave Chrome open for user to log in
        print("✓ Login page opened!")
        
    except Exception as e:
        print(f"✗ Error opening login page: {e}")
        return False
    
    print("\n" + "="*60)
    print("INSTRUCTIONS:")
    print("="*60)
    print("1. Switch to the Chrome window that just opened")
    print("2. Log in with your credentials (solve the captcha)")
    print("3. Wait until you're successfully logged in")
    print("4. Come back here and press Enter...")
    print("\n⚠️  IMPORTANT: Keep Chrome open after this!")
    print("   (Options 2 & 3 will use this same Chrome window)")
    print("="*60)
    input()
    
    if extract_cookies():
        print("\n✅ SUCCESS! Cookies saved!")
        return True
    else:
        print("\n✗ Failed to extract cookies")
        return False

# ============================================================
# MAIN
# ============================================================

def show_help():
    """Show usage instructions"""
    print("""
Astrosat Automation Tool - All-in-One
=====================================

MODES:
  extract_cookies  - Extract authentication cookies (run once)
  make_links       - Extract download links from archive
  download         - Download files (with resume support)
  reset_progress   - Reset download progress and start fresh
  stats            - Show current download statistics

USAGE:
  python astrosat_automation.py [mode]

WORKFLOW:
  1. Extract cookies (one-time):
     python astrosat_automation.py extract_cookies
  
  2. Make links:
     python astrosat_automation.py make_links
  
  3. Download files:
     python astrosat_automation.py download
     (Can stop and resume anytime!)

CONFIGURATION:
  Edit variables at the top of this script:
  - QUERY_PARAMS (search parameters)
  - INSTRUMENTS (which instruments to include)
  - SEARCH_FILTERS (date ranges, time on source, etc.)
  - File paths and download settings

PROGRESS TRACKING:
  - Downloads are tracked in: {PROGRESS_FILE}
  - Failed downloads saved separately
  - Can stop/resume anytime - progress is saved automatically
  - Use 'reset_progress' to start fresh

EXAMPLES:
  # First time setup
  python astrosat_automation.py extract_cookies
  
  # Extract links for a target
  python astrosat_automation.py make_links
  
  # Download all files (can stop/resume)
  python astrosat_automation.py download
  
  # Check progress
  python astrosat_automation.py stats
  
  # Start over
  python astrosat_automation.py reset_progress
""".format(PROGRESS_FILE=PROGRESS_FILE))

def show_stats():
    """Show download statistics"""
    tracker = ProgressTracker()
    stats = tracker.get_stats()
    
    print("\n" + "="*60)
    print("DOWNLOAD STATISTICS")
    print("="*60)
    print(f"Total links: {stats['total']}")
    print(f"Completed: {stats['completed']}")
    print(f"Failed: {stats['failed']}")
    print(f"Remaining: {stats['remaining']}")
    print(f"Progress: {stats['progress_pct']:.1f}%")
    
    if tracker.data.get('started_at'):
        print(f"\nStarted: {tracker.data['started_at']}")
    if tracker.data.get('last_updated'):
        print(f"Last updated: {tracker.data['last_updated']}")
    
    if stats['failed'] > 0:
        print(f"\n⚠️  {stats['failed']} failed downloads")
        print(f"See: {PROGRESS_FILE}")

def show_menu():
    """Show interactive menu with current status"""
    print("\n" + "="*60)
    print("ASTROSAT AUTOMATION TOOL")
    print("="*60)
    
    # Show current status
    print("\n📊 Current Status:")
    
    # Check for cookies
    if os.path.exists(COOKIE_FILE):
        with open(COOKIE_FILE, 'r') as f:
            data = json.load(f)
            timestamp = data.get('timestamp', 'Unknown')
            
            # Calculate cookie age
            try:
                cookie_time = datetime.fromisoformat(timestamp)
                age_days = (datetime.now() - cookie_time).days
                age_str = f"{age_days} days old"
                
                if age_days > 7:
                    age_str += " ⚠️ may be expired"
            except:
                age_str = "unknown age"
        
        print(f"  ✓ Cookies found (saved: {timestamp}, {age_str})")
    else:
        print(f"  ✗ No cookies found")
    
    # Check for links
    if os.path.exists(LINKS_FILE):
        with open(LINKS_FILE, 'r') as f:
            links = json.load(f)
        print(f"  ✓ Links file found ({len(links)} links)")
    else:
        print(f"  ✗ No links file found")
    
    # Check progress
    if os.path.exists(PROGRESS_FILE):
        tracker = ProgressTracker()
        stats = tracker.get_stats()
        print(f"  📥 Download progress: {stats['completed']}/{stats['total']} completed ({stats['progress_pct']:.1f}%)")
        if stats['failed'] > 0:
            print(f"     ⚠️  {stats['failed']} failed")
    
    # Show menu options
    print("\n" + "="*60)
    print("What would you like to do?")
    print("="*60)
    print("1. Extract/refresh cookies (opens Chrome - keep it open!)")
    print("2. Make download links (single source)")
    print("3. Make download links (batch mode - multiple sources)")
    print("4. Download files (uses open Chrome)")
    print("5. Show download statistics")
    print("6. Reset download progress")
    print("7. Exit (closes Chrome)")
    print("="*60)

def interactive_mode():
    """Run in interactive menu mode"""
    while True:
        show_menu()
        
        try:
            choice = input("\nEnter your choice (1-7): ").strip()
            
            if choice == "1":
                print("\n" + "="*60)
                print("STARTING: Extract Cookies")
                print("="*60)
                extract_cookies_mode()
                input("\nPress Enter to return to menu...")
                
            elif choice == "2":
                print("\n" + "="*60)
                print("STARTING: Make Links")
                print("="*60)
                
                # Check for cookies first
                if not os.path.exists(COOKIE_FILE):
                    print("\n⚠️  Warning: No saved session found!")
                    print("You should run option 1 first to log in.")
                    response = input("Continue anyway? (y/n): ").strip().lower()
                    if response != 'y':
                        continue
                
                # Check if Chrome is running
                if not check_debug_session():
                    print("\n✗ Error: Chrome is not running!")
                    print("Run option 1 first to open Chrome and log in.")
                    input("\nPress Enter to return to menu...")
                    continue
                
                make_links(interactive=True)
                input("\nPress Enter to return to menu...")
                
            elif choice == "3":
                print("\n" + "="*60)
                print("STARTING: Batch Mode")
                print("="*60)
                
                # Check Chrome is running
                if not check_debug_session():
                    print("\n✗ Error: Chrome is not running!")
                    print("Run option 1 first to open Chrome and log in.")
                    input("\nPress Enter to return to menu...")
                    continue
                
                batch_process_sources()
                input("\nPress Enter to return to menu...")
                
            elif choice == "4":
                print("\n" + "="*60)
                print("STARTING: Download Files")
                print("="*60)
                
                # Check for links file
                if not os.path.exists(LINKS_FILE):
                    print("\n✗ Error: No links file found!")
                    print("You need to run 'Make download links' first.")
                    input("\nPress Enter to return to menu...")
                    continue
                
                # Check if Chrome is running
                if not check_debug_session():
                    print("\n✗ Error: Chrome is not running!")
                    print("Run option 1 first to open Chrome and log in.")
                    input("\nPress Enter to return to menu...")
                    continue
                
                download_links()
                input("\nPress Enter to return to menu...")
                
            elif choice == "5":
                show_stats()
                input("\nPress Enter to return to menu...")
                
            elif choice == "6":
                print("\n⚠️  This will reset all download progress!")
                response = input("Are you sure? (y/n): ").strip().lower()
                if response == 'y':
                    tracker = ProgressTracker()
                    tracker.reset()
                    input("\nPress Enter to return to menu...")
                
            elif choice == "7":
                # Close Chrome if it's running
                try:
                    options = Options()
                    options.add_experimental_option("debuggerAddress", "localhost:9222")
                    driver = webdriver.Chrome(options=options)
                    driver.quit()
                    print("\n✓ Chrome closed")
                except:
                    pass  # Chrome wasn't running
                
                print("👋 Goodbye!")
                break
                
            else:
                print("\n✗ Invalid choice. Please enter 1-7.")
                time.sleep(1)
                
        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"\n✗ Error: {e}")
            input("\nPress Enter to return to menu...")

def main():
    if len(sys.argv) < 2:
        # No arguments provided - run interactive menu
        interactive_mode()
        return
    
    # Command-line argument mode (original behavior)
    mode = sys.argv[1].lower()
    
    if mode == "extract_cookies":
        extract_cookies_mode()
    elif mode == "make_links":
        # Interactive source selection by default
        # Use --no-interactive flag to skip and use config values
        interactive = "--no-interactive" not in sys.argv
        make_links(interactive=interactive)
    elif mode == "download":
        download_links()
    elif mode == "reset_progress":
        tracker = ProgressTracker()
        tracker.reset()
    elif mode == "stats":
        show_stats()
    elif mode == "help" or mode == "-h" or mode == "--help":
        show_help()
    else:
        print(f"Unknown mode: {mode}")
        show_help()

if __name__ == "__main__":
    main()
