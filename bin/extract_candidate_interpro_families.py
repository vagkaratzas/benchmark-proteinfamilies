#!/usr/bin/env python3
"""Map valid InterPro accessions onto the member-database families that implement them.

One InterPro entry can name families in several member databases, so the output has one row per
(interpro_id, db, dbkey) pair rather than one per InterPro entry.
"""

import argparse
import gzip
import re
import xml.etree.ElementTree as ET


ALLOWED_DBS = {"PFAM", "PANTHER", "NCBIFAM", "HAMAP"}
ENTRY_KEYS = ("id", "protein_count", "short_name")
MEMBER_KEYS = ("db", "dbkey", "name")
MEMBER_LIST_RE = re.compile(rb"<member_list\b.*?</member_list>", re.S)


def parse_interpro(interpro_xml_gz, valid_ids_file, output_tsv):
    valid_ids = set()
    with open(valid_ids_file) as f:
        for line in f:
            line = line.strip()
            if line:
                valid_ids.add(line)

    with gzip.open(interpro_xml_gz) as f:
        xml = f.read()
    entries = xml.split(b"<interpro ")[1:]
    if not entries or not xml[-100:].rstrip().endswith(b"</interprodb>"):
        raise ValueError(f"Not a complete InterPro XML file: {interpro_xml_gz}")

    with open(output_tsv, "w") as out:
        out.write("interpro_id\tprotein_count\tshort_name\tdb\tdbkey\tname\n")

        # Only start tags and wanted member lists are parsed: the file is mostly other annotation.
        for entry in entries:
            start, _, body = entry.partition(b">")
            if b"Family" not in start:
                continue
            elem = ET.fromstring(b"<interpro " + start + b"/>")
            if (
                elem.get("id") not in valid_ids
                or elem.get("type") != "Family"
                or elem.get("is-llm") == "true"
            ):
                continue
            members = MEMBER_LIST_RE.search(body)
            for member in ET.fromstring(members.group()) if members else ():
                if member.get("db") in ALLOWED_DBS:
                    row = [elem.get(key, "") for key in ENTRY_KEYS]
                    row += [member.get(key, "") for key in MEMBER_KEYS]
                    out.write("\t".join(row) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Parse InterPro XML and extract metadata."
    )
    parser.add_argument("interpro_xml_gz", help="Path to interpro XML .gz file")
    parser.add_argument(
        "valid_ids_file", help="Text file with valid interpro IDs (one per line)"
    )
    parser.add_argument("output_tsv", help="Path to output TSV file")

    args = parser.parse_args()
    parse_interpro(args.interpro_xml_gz, args.valid_ids_file, args.output_tsv)
