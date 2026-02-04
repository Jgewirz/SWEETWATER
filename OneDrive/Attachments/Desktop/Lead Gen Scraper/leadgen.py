#!/usr/bin/env python
"""
Lead Generation CLI - Unified command-line interface.

Usage:
    python leadgen.py status                    # Show database stats
    python leadgen.py scrape linkedin -n 10     # Scrape LinkedIn employees
    python leadgen.py intent detect -n 20       # Detect intent signals
    python leadgen.py enrich emails -n 100      # Enrich with emails
    python leadgen.py export csv -o leads.csv   # Export to CSV

Run 'python leadgen.py --help' for full command list.
"""
import sys
import os

# Add package to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lead_gen_scraper.cli.main import main

if __name__ == '__main__':
    main()
