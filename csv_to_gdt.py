#!/usr/bin/env python3
"""
csv_to_gdt_simple.py

Simple CSV -> Gretl .gdt exporter (pure stdlib) with sanitization of
variable names and (safe) replacement of '-' in text cells.

Rules added per request:
 - after replacing bad chars with underscores, ensure the very first character
   of each variable name is an English letter; if not — prefix with 'v'.
 - ensure variable names are no longer than 30 characters (truncate if longer).
 - uniqueness preserved by adding suffixes like _2, _3; suffixes are included
   within the 30-char limit.
"""
from __future__ import annotations
import argparse
import csv
import os
import sys
import re
from xml.etree import ElementTree as ET
from xml.dom import minidom
from typing import List, Tuple, Optional

MAX_VAR_LENGTH = 30

def detect_dialect_and_header(path: str, sample_bytes: int = 8192) -> Tuple[csv.Dialect, bool]:
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        sample = fh.read(sample_bytes)
        sniffer = csv.Sniffer()
        try:
            dialect = sniffer.sniff(sample)
        except Exception:
            dialect = csv.get_dialect('excel')
        try:
            has_header = sniffer.has_header(sample)
        except Exception:
            has_header = True
    return dialect, has_header

def quote_if_needed(val: str) -> str:
    if val is None:
        return ""
    s = str(val)
    if s == "":
        return ""
    if any(ch.isspace() for ch in s):
        s = s.replace('"', '\\"')
        return f'"{s}"'
    return s
_re_bad_var = re.compile(r'[^A-Za-z0-9_]')

def sanitize_varname_base(name: str) -> str:
    """
    Step 1: replace bad characters with underscore
    Step 2: if first character is not an ASCII letter, prefix with 'v'
    Step 3: truncate to MAX_VAR_LENGTH (note: uniqueness suffix will be applied later)
    """
    s = str(name or "").strip()
    if s == "":
        s = "var"
    s = _re_bad_var.sub("_", s)
    if not re.match(r'^[A-Za-z]', s):
        s = "v" + s
    if len(s) > MAX_VAR_LENGTH:
        s = s[:MAX_VAR_LENGTH]
    return s

def make_unique_varnames(sanitized_list: List[str], max_len: int = MAX_VAR_LENGTH) -> List[str]:
    seen = {} 
    final = []
    for base in sanitized_list:
        if base not in seen:
            seen[base] = 1
            final.append(base)
        else:
            count = seen[base] + 1
            while True:
                suffix = f"_{count}"
                allowed_base_len = max_len - len(suffix)
                if allowed_base_len < 1:
                    candidate = f"v{suffix}"[:max_len]
                else:
                    candidate = base[:allowed_base_len] + suffix
                if candidate not in seen:
                    seen[base] = count
                    seen[candidate] = 1
                    final.append(candidate)
                    break
                count += 1
    return final

def make_varnames(header: Optional[List[str]], ncols: int) -> List[str]:
    if header:
        bases = []
        for name in header:
            nm = (name or "").strip()
            if nm == "":
                nm = "var"
            nm_s = sanitize_varname_base(nm)
            bases.append(nm_s)
        final = make_unique_varnames(bases, MAX_VAR_LENGTH)
        return final
    else:
        bases = [f"v{i+1}" for i in range(ncols)]
        return make_unique_varnames(bases, MAX_VAR_LENGTH)
_num_re = re.compile(r'^[+-]?\d+(\.\d+)?([eE][+-]?\d+)?$')

def is_numeric_like(s: str) -> bool:
    if s is None:
        return False
    s = str(s).strip()
    if s == "":
        return False
    return bool(_num_re.match(s))

def sanitize_cell_value(value: str) -> Tuple[str, bool]:
    """
    Return (sanitized_value, changed_flag).
    Rule: if value looks like a number (including negative numbers), don't change.
    Otherwise, replace '-' with '_' and return changed_flag accordingly.
    """
    if value is None:
        return "", False
    v = str(value)
    vs = v.strip()
    if vs == "":
        return "", False
    # if it's numeric-like token, do not touch
    if is_numeric_like(vs):
        return vs, False
    # otherwise replace hyphens with underscores
    new = v.replace("-", "_")
    changed = (new != v)
    return new, changed

# --- CSV reading/writing
def csv_to_rows(path: str, dialect: csv.Dialect, delimiter_override: Optional[str]=None) -> Tuple[List[str], List[List[str]]]:
    open_args = dict(encoding='utf-8', errors='replace', newline='')
    with open(path, 'r', **open_args) as fh:
        if delimiter_override is not None:
            class D(csv.Dialect):
                delimiter = delimiter_override
                quotechar = '"'
                doublequote = True
                skipinitialspace = False
                lineterminator = '\n'
                quoting = csv.QUOTE_MINIMAL
            reader = csv.reader(fh, D())
        else:
            reader = csv.reader(fh, dialect)
        rows = [list(r) for r in reader]
    if not rows:
        return None, []
    return rows[0], rows[1:]

def write_gdt(output_path: str,
              varnames: List[str],
              rows: List[List[str]],
              meta_name: str = "data",
              frequency: str = "special:1",
              startobs: str = "1",
              series_type: str = "time-series"):
    root = ET.Element('gretldata',
                      attrib={
                          'version': "1.4",
                          'name': meta_name,
                          'frequency': frequency,
                          'startobs': startobs,
                          'endobs': str(len(rows)),
                          'type': series_type
                      })
    desc = ET.SubElement(root, 'description')
    desc.text = "Imported from CSV"

    vars_elem = ET.SubElement(root, 'variables', attrib={'count': str(len(varnames))})
    for v in varnames:
        ET.SubElement(vars_elem, 'variable', attrib={'name': v})

    obs_elem = ET.SubElement(root, 'observations', attrib={'count': str(len(rows)), 'labels': "false"})
    for r in rows:
        cells = [c if c is not None else "" for c in r]
        if len(cells) < len(varnames):
            cells = cells + [""] * (len(varnames) - len(cells))
        elif len(cells) > len(varnames):
            cells = cells[:len(varnames)]
        joined = " ".join(quote_if_needed(c) for c in cells)
        ob = ET.SubElement(obs_elem, 'obs')
        ob.text = joined

    raw_xml = ET.tostring(root, encoding='utf-8')
    parsed = minidom.parseString(raw_xml)
    pretty = parsed.toprettyxml(indent="  ", encoding='utf-8')

    doctype_line = b'<!DOCTYPE gretldata SYSTEM "gretldata.dtd">\n'
    parts = pretty.split(b'\n', 1)
    with open(output_path, 'wb') as outfh:
        outfh.write(parts[0] + b'\n')
        outfh.write(doctype_line)
        if len(parts) > 1:
            outfh.write(parts[1])

def main(argv=None):
    p = argparse.ArgumentParser(description="Simple CSV -> GDT exporter with sanitization.")
    p.add_argument('csvfile', help='Input CSV file')
    p.add_argument('-o', '--out', help='Output .gdt path (default: same name as CSV with .gdt)')
    p.add_argument('--no-header', dest='no_header', action='store_true', help='Treat file as no header --> variable names v1,v2,...')
    p.add_argument('--delimiter', '-d', default=None, help='Force delimiter (e.g. "," or ";" or "\\t")')
    p.add_argument('--name', default=None, help='Gretl dataset name (default: base filename)')
    p.add_argument('--frequency', default='special:1', help='frequency attribute in gdt (default "special:1")')
    p.add_argument('--startobs', default='1', help='startobs attribute (default "1")')
    args = p.parse_args(argv)

    if not os.path.isfile(args.csvfile):
        print("CSV file not found:", args.csvfile, file=sys.stderr)
        sys.exit(2)

    try:
        dialect, has_header_guess = detect_dialect_and_header(args.csvfile)
    except Exception:
        dialect = csv.get_dialect('excel')
        has_header_guess = True

    header_row, remaining = csv_to_rows(args.csvfile, dialect, delimiter_override=args.delimiter)
    if header_row is None and not remaining:
        print("Empty CSV or could not read rows.", file=sys.stderr)
        sys.exit(3)

    if args.no_header:
        all_rows = []
        if header_row is not None:
            all_rows.append(header_row)
        all_rows.extend(remaining)
        ncols = max((len(r) for r in all_rows), default=0)
        varnames = make_varnames(None, ncols)
        rows = all_rows
    else:
        header = [h for h in header_row] if header_row is not None else None
        ncols = max((len(r) for r in remaining), default=(len(header) if header else 0))
        varnames = make_varnames(header, ncols)
        rows = remaining

    cell_replacements = 0
    sanitized_rows = []
    for r in rows:
        newrow = []
        for c in r:
            newc, changed = sanitize_cell_value(c)
            if changed:
                cell_replacements += 1
            newrow.append(newc)
        sanitized_rows.append(newrow)
    rows = sanitized_rows

    # --- report variable-name changes (detect how many original header names differed after sanitization/uniqueness)
    varname_changes = 0
    if header_row is not None and not args.no_header:
        original_header = header_row
        for i, orig in enumerate(original_header):
            orig_s = (orig or "").strip()
            base_sanit = sanitize_varname_base(orig_s)
            final = varnames[i] if i < len(varnames) else f"v{i+1}"
            if base_sanit != final and sanitize_varname_base(orig_s) != final:
                varname_changes += 1
            else:
                if orig_s != final:
                    varname_changes += 1

    outpath = args.out if args.out else os.path.splitext(args.csvfile)[0] + '.gdt'
    meta_name = args.name if args.name else os.path.splitext(os.path.basename(args.csvfile))[0]

    write_gdt(outpath, varnames, rows, meta_name=meta_name, frequency=args.frequency, startobs=args.startobs)

    # summary to user
    print(f"Wrote GDT file: {outpath}")
    if varname_changes:
        print(f"Sanitized {varname_changes} variable name(s) (replaced invalid chars / prefixed digits / truncated).")
    else:
        print("No variable names required sanitization.")
    if cell_replacements:
        print(f"Replaced '-' → '_' in {cell_replacements} text cell(s). Numerical negatives kept intact.")
    else:
        print("No in-cell '-' replacements needed.")

if __name__ == '__main__':
    main()